// Importing a game: the phone's folder picker, then a copy into
// LocalState\games.
//
// A Ren'Py game runs from a directory Python can open files in, and on a
// phone without full file system access (interop unlock alone) that is
// LocalState and nothing else: Documents, Downloads and the SD card refuse
// the app's Win32 calls. The storage API is let through, though, for a
// folder the user picks -- so the game (its game folder, which is all of it
// that Ren'Py runs) is copied with it, file by file, and runs from the copy.
// An error says which step and which file it came from.
//
// The picker is started on the view's thread (where Ren'Py calls from); the
// copy runs on the thread pool, and its progress is read by the launcher
// (app/launcher) through _renpy_w10m.import_status().

#include <windows.h>

#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Storage.h>
#include <winrt/Windows.Storage.Pickers.h>
#include <winrt/Windows.Storage.Streams.h>

#include <cstdio>
#include <mutex>
#include <string>
#include <vector>

#include "importer.h"

using namespace winrt;
using namespace winrt::Windows::Foundation;
using namespace winrt::Windows::Storage;
using namespace winrt::Windows::Storage::Pickers;
using namespace winrt::Windows::Storage::Streams;

namespace {

std::mutex g_lock;
ImportStatus g_status;
void (*g_log)(const char *) = nullptr;

void Log(const std::string &text)
{
    if (g_log) {
        g_log(("import: " + text).c_str());
    }
}

std::string Utf8(std::wstring_view w)
{
    if (w.empty()) {
        return {};
    }
    int n = WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s(n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), s.data(), n, nullptr, nullptr);
    return s;
}

void SetState(const char *state, const std::string &error = {})
{
    std::lock_guard<std::mutex> lock(g_lock);
    g_status.state = state;
    if (!error.empty()) {
        g_status.error = error;
    }
}

struct Entry {
    StorageFile file{ nullptr };
    std::wstring dir; // relative, "" or "game\\images"
};

IAsyncAction Collect(StorageFolder folder, std::wstring rel, std::vector<Entry> &out)
{
    for (auto const &f : co_await folder.GetFilesAsync()) {
        out.push_back(Entry{ f, rel });
        {
            std::lock_guard<std::mutex> lock(g_lock);
            g_status.total = (int)out.size();
        }
    }
    for (auto const &d : co_await folder.GetFoldersAsync()) {
        std::wstring name(d.Name());
        co_await Collect(d, rel.empty() ? name : rel + L"\\" + name, out);
    }
}

std::string Hex(int32_t code)
{
    char rv[16];
    snprintf(rv, sizeof(rv), "0x%08x", (unsigned)code);
    return rv;
}

// The second way to copy a file, for when StorageFile.CopyAsync fails: its
// bytes, read and written by the app.
IAsyncAction CopyByStreams(StorageFile src, StorageFolder dir)
{
    StorageFile dst = co_await dir.CreateFileAsync(src.Name(), CreationCollisionOption::ReplaceExisting);
    auto in = co_await src.OpenReadAsync();
    auto out = co_await dst.OpenAsync(FileAccessMode::ReadWrite);
    co_await RandomAccessStream::CopyAndCloseAsync(in.GetInputStreamAt(0), out.GetOutputStreamAt(0));
    in.Close();
}

fire_and_forget Import()
{
    // What the import is doing, for the error it may end with.
    std::string step = "opening the folder picker";

    try {
        FolderPicker picker;
        picker.SuggestedStartLocation(PickerLocationId::Downloads);
        picker.FileTypeFilter().Append(L"*");
        picker.ViewMode(PickerViewMode::List);

        SetState("picking");
        Log("folder picker shown");
        StorageFolder folder = co_await picker.PickSingleFolderAsync();
        if (!folder) {
            Log("no folder picked");
            SetState("cancelled");
            co_return;
        }

        std::wstring name(folder.Name());
        {
            std::lock_guard<std::mutex> lock(g_lock);
            g_status.name = Utf8(name);
        }
        Log("picked " + Utf8(folder.Path()));

        // A game's base directory has game\ in it. Picking game\ itself is
        // the likely mistake; its parent cannot be reached from here.
        step = "looking for the game folder in " + Utf8(name);
        IStorageItem item = co_await folder.TryGetItemAsync(L"game");
        StorageFolder game = item ? item.try_as<StorageFolder>() : nullptr;
        if (!game) {
            SetState("failed", name == L"game" ? "pick the folder that contains game, not game itself"
                                                : "there is no game folder in " + Utf8(name));
            co_return;
        }

        co_await resume_background();

        // Only game\: it is all of a game Ren'Py runs (the engine is the
        // app's own), and a PC release has an engine, a Python and more
        // beside it -- hundreds of megabytes, and paths too long to copy.
        step = "listing the files of " + Utf8(name) + "\\game";
        SetState("listing");
        std::vector<Entry> entries;
        co_await Collect(game, L"game", entries);
        Log("copying " + std::to_string(entries.size()) + " files of " + Utf8(name) + "\\game");

        step = "making LocalState\\games\\" + Utf8(name);
        StorageFolder games =
            co_await ApplicationData::Current().LocalFolder().CreateFolderAsync(L"games", CreationCollisionOption::OpenIfExists);
        StorageFolder root = co_await games.CreateFolderAsync(name, CreationCollisionOption::OpenIfExists);
        {
            std::lock_guard<std::mutex> lock(g_lock);
            g_status.path = Utf8(root.Path());
        }

        SetState("copying");
        std::wstring current_dir = L"\x1";
        StorageFolder target{ nullptr };
        int second_way = 0;
        for (auto const &e : entries) {
            if (e.dir != current_dir) {
                step = "making the folder " + Utf8(e.dir);
                target = root;
                size_t start = 0;
                while (start < e.dir.size()) {
                    size_t end = e.dir.find(L'\\', start);
                    if (end == std::wstring::npos) {
                        end = e.dir.size();
                    }
                    target = co_await target.CreateFolderAsync(e.dir.substr(start, end - start),
                                                               CreationCollisionOption::OpenIfExists);
                    start = end + 1;
                }
                current_dir = e.dir;
            }

            step = "copying " + Utf8(e.dir) + "\\" + Utf8(e.file.Name());
            bool copied = false;
            try {
                co_await e.file.CopyAsync(target, e.file.Name(), NameCollisionOption::ReplaceExisting);
                copied = true;
            } catch (hresult_error const &first) {
                Log(step + ": " + Utf8(first.message()) + " (" + Hex(first.code()) + "); copying its bytes instead");
            }
            if (!copied) {
                co_await CopyByStreams(e.file, target);
                second_way++;
            }

            std::lock_guard<std::mutex> lock(g_lock);
            g_status.done += 1;
        }

        Log("done: " + Utf8(name) + (second_way ? ", " + std::to_string(second_way) + " files copied the second way" : ""));
        SetState("done");
    } catch (hresult_error const &e) {
        std::string error = step + ": " + Utf8(e.message()) + " (" + Hex(e.code()) + ")";
        Log("failed, " + error);
        SetState("failed", error);
    } catch (std::exception const &e) {
        Log("failed, " + step + ": " + e.what());
        SetState("failed", step + ": " + e.what());
    } catch (...) {
        Log("failed, " + step);
        SetState("failed", step + ": unexpected error");
    }
}

} // namespace

void ImportSetLog(void (*log)(const char *))
{
    g_log = log;
}

bool ImportStart()
{
    {
        std::lock_guard<std::mutex> lock(g_lock);
        if (g_status.state == "picking" || g_status.state == "listing" || g_status.state == "copying") {
            return false;
        }
        g_status = ImportStatus{};
    }
    Import();
    return true;
}

ImportStatus ImportGetStatus()
{
    std::lock_guard<std::mutex> lock(g_lock);
    return g_status;
}
