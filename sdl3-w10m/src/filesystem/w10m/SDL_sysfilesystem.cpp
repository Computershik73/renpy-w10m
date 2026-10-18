/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  Paths: the package's install directory is the base path (read-only), the
  app's LocalState the root of every preference path.
*/

#include "SDL_internal.h"

#ifdef SDL_FILESYSTEM_W10M

#include <unknwn.h>
#include <winrt/Windows.ApplicationModel.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Storage.h>

#include <string>

extern "C" {
#include "../SDL_sysfilesystem.h"
#include "../../core/windows/SDL_windows.h"
}

using namespace winrt;
using namespace winrt::Windows::Storage;

static char *Utf8WithSlash(std::wstring path)
{
    if (path.empty()) {
        return NULL;
    }
    if (path.back() != L'\\') {
        path += L'\\';
    }
    return WIN_StringToUTF8W(path.c_str());
}

extern "C" char *SDL_SYS_GetBasePath(void)
{
    try {
        return Utf8WithSlash(std::wstring(winrt::Windows::ApplicationModel::Package::Current().InstalledLocation().Path()));
    } catch (hresult_error const &e) {
        WIN_SetErrorFromHRESULT("Package::InstalledLocation", e.code());
        return NULL;
    }
}

extern "C" char *SDL_SYS_GetPrefPath(const char *org, const char *app)
{
    std::wstring path;
    try {
        path = std::wstring(ApplicationData::Current().LocalFolder().Path());
    } catch (hresult_error const &e) {
        WIN_SetErrorFromHRESULT("ApplicationData::LocalFolder", e.code());
        return NULL;
    }

    for (const char *part : { org, app }) {
        if (!part || !*part) {
            continue;
        }
        wchar_t *w = WIN_UTF8ToStringW(part);
        if (!w) {
            return NULL;
        }
        path += L'\\';
        path += w;
        SDL_free(w);
        if (!CreateDirectoryW(path.c_str(), NULL) && GetLastError() != ERROR_ALREADY_EXISTS) {
            WIN_SetError("Couldn't create a preference directory");
            return NULL;
        }
    }

    return Utf8WithSlash(path);
}

extern "C" char *SDL_SYS_GetUserFolder(SDL_Folder folder)
{
    try {
        switch (folder) {
        case SDL_FOLDER_HOME:
        case SDL_FOLDER_SAVEDGAMES:
            return Utf8WithSlash(std::wstring(ApplicationData::Current().LocalFolder().Path()));
        case SDL_FOLDER_DOCUMENTS:
            return Utf8WithSlash(std::wstring(KnownFolders::DocumentsLibrary().Path()));
        case SDL_FOLDER_PICTURES:
            return Utf8WithSlash(std::wstring(KnownFolders::PicturesLibrary().Path()));
        case SDL_FOLDER_MUSIC:
            return Utf8WithSlash(std::wstring(KnownFolders::MusicLibrary().Path()));
        case SDL_FOLDER_VIDEOS:
            return Utf8WithSlash(std::wstring(KnownFolders::VideosLibrary().Path()));
        default:
            break;
        }
    } catch (hresult_error const &e) {
        WIN_SetErrorFromHRESULT("KnownFolders", e.code());
        return NULL;
    }

    SDL_Unsupported();
    return NULL;
}

extern "C" char *SDL_SYS_GetCurrentDirectory(void)
{
    wchar_t buffer[MAX_PATH + 1];
    DWORD n = GetCurrentDirectoryW(SDL_arraysize(buffer), buffer);
    if (!n || n >= SDL_arraysize(buffer)) {
        WIN_SetError("Couldn't get the current directory");
        return NULL;
    }
    return Utf8WithSlash(buffer);
}

#endif // SDL_FILESYSTEM_W10M
