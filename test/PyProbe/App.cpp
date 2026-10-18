// PyProbe: the embedded CPython 3.12 on Windows 10 Mobile, alone.
//
// A CoreApplication view with nothing on screen. It starts the interpreter
// the way the Ren'Py shell does -- statically linked, home and module path in
// the package -- runs probe.py, and writes what happened to
// LocalState\probe.log, which tools/phone.py fetches.

#include <windows.h>

#include <winrt/Windows.ApplicationModel.h>
#include <winrt/Windows.ApplicationModel.Core.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Storage.h>
#include <winrt/Windows.UI.Core.h>

#include <Python.h>

#include <cstdio>
#include <io.h>
#include <string>

using namespace winrt;
using namespace winrt::Windows::ApplicationModel;
using namespace winrt::Windows::ApplicationModel::Core;
using namespace winrt::Windows::UI::Core;

static FILE *g_log;

static void logf(const char *fmt, ...) {
    if (!g_log) return;
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fputc('\n', g_log);
    fflush(g_log);
}

static LONG WINAPI crash_filter(EXCEPTION_POINTERS *ep) {
    logf("CRASH code=0x%08lx address=%p exe_base=%p", ep->ExceptionRecord->ExceptionCode,
         ep->ExceptionRecord->ExceptionAddress, (void *) GetModuleHandleW(nullptr));
    return EXCEPTION_CONTINUE_SEARCH;
}

static void check(PyStatus status, const char *what) {
    if (PyStatus_Exception(status)) {
        logf("%s failed: %s (%s)", what, status.err_msg ? status.err_msg : "?", status.func ? status.func : "?");
        if (g_log) fclose(g_log);
        ExitProcess(1);
    }
}

static int run_python(const std::wstring &install, const std::wstring &local) {
    // _wputenv_s, not SetEnvironmentVariableW: os.environ is read from the
    // C runtime's copy of the environment, which only the former updates.
    _wputenv_s(L"RENPY_W10M_LOCAL", local.c_str());
    _wputenv_s(L"RENPY_W10M_INSTALL", install.c_str());

    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    check(Py_PreInitialize(&pre), "Py_PreInitialize");

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    std::wstring lib = install + L"\\lib\\python3.12";
    check(PyConfig_SetString(&config, &config.home, install.c_str()), "home");
    check(PyConfig_SetString(&config, &config.program_name, L"python"), "program_name");
    config.module_search_paths_set = 1;
    check(PyWideStringList_Append(&config.module_search_paths, lib.c_str()), "path");
    config.write_bytecode = 0;
    config.install_signal_handlers = 0;
    config.buffered_stdio = 0;
    // site is imported by probe.py, where a failure has a traceback.
    config.site_import = 0;

    logf("Py_InitializeFromConfig");
    check(Py_InitializeFromConfig(&config), "Py_InitializeFromConfig");
    PyConfig_Clear(&config);
    logf("interpreter up: %s", Py_GetVersion());

    int rv = PyRun_SimpleString("import probe\nprobe.main()\n");
    logf("probe returned %d", rv);
    Py_FinalizeEx();
    return rv;
}

struct View : implements<View, IFrameworkView> {
    void Initialize(CoreApplicationView const &) {}
    void Load(hstring const &) {}
    void Uninitialize() {}
    void SetWindow(CoreWindow const &) {}

    void Run() {
        CoreWindow window = CoreWindow::GetForCurrentThread();
        window.Activate();

        std::wstring install(Package::Current().InstalledLocation().Path());
        std::wstring local(winrt::Windows::Storage::ApplicationData::Current().LocalFolder().Path());

        g_log = _wfopen((local + L"\\probe.log").c_str(), L"w");
        // An app has no console: give the C streams, and through them
        // Python's sys.stdout and sys.stderr, a file each.
        // Python takes descriptors 1 and 2, whatever the streams say, so
        // the files are put there too.
        _wfreopen((local + L"\\stdout.txt").c_str(), L"w", stdout);
        _wfreopen((local + L"\\stderr.txt").c_str(), L"w", stderr);
        _dup2(_fileno(stdout), 1);
        _dup2(_fileno(stderr), 2);
        logf("stdout fd=%d stderr fd=%d", _fileno(stdout), _fileno(stderr));
        SetUnhandledExceptionFilter(crash_filter);
        logf("PyProbe starting; install=%ls", install.c_str());

        // Which of the DLLs the SDL probe and the game import does this
        // phone have? A missing one stops a package before its first line
        // runs, so it is asked here, from a package that does start.
        static const wchar_t *dlls[] = {
            L"libEGL.dll", L"libGLESv2.dll", L"d3d11.dll", L"d3dcompiler_47.dll", L"dxgi.dll",
            L"api-ms-win-mm-time-l1-1-0.dll", L"api-ms-win-core-kernel32-legacy-l1-1-1.dll",
            L"api-ms-win-core-libraryloader-l1-2-2.dll", L"api-ms-win-core-winrt-l1-1-0.dll",
            L"mmdevapi.dll", L"avrt.dll", L"xaudio2_9.dll", L"user32.dll", L"oleaut32.dll",
            L"api-ms-win-core-version-l1-1-0.dll", L"winmm.dll", L"mfplat.dll",
        };
        for (const wchar_t *dll : dlls) {
            HMODULE h = LoadLibraryExW(dll, nullptr, 0);
            logf("load %ls: %s (%lu)", dll, h ? "ok" : "FAILED", h ? 0 : GetLastError());
        }

        // imports.txt, when the package has one: every function another
        // executable imports, as "dll!name" or "dll!#ordinal" (written by
        // tools/check-imports.py). A function the phone's DLL lacks stops
        // that executable from loading at all, with nothing in any log.
        if (FILE *f = _wfopen((install + L"\\imports.txt").c_str(), L"r")) {
            char line[512];
            int checked = 0, missing = 0;
            while (fgets(line, sizeof(line), f)) {
                line[strcspn(line, "\r\n")] = 0;
                char *bang = strchr(line, '!');
                if (!bang) continue;
                *bang = 0;
                const char *fn = bang + 1;
                HMODULE h = LoadLibraryExA(line, nullptr, 0);
                FARPROC p = nullptr;
                if (h) {
                    p = fn[0] == '#' ? GetProcAddress(h, MAKEINTRESOURCEA(atoi(fn + 1))) : GetProcAddress(h, fn);
                }
                checked++;
                if (!p) {
                    missing++;
                    logf("MISSING %s!%s%s", line, fn, h ? "" : " (no DLL)");
                }
            }
            fclose(f);
            logf("imports checked: %d, missing: %d", checked, missing);
        }

        DWORD t0 = GetTickCount();
        int rv = run_python(install, local);
        logf("done in %lu ms, rv=%d", GetTickCount() - t0, rv);
        fclose(g_log);
        g_log = nullptr;

        CoreApplication::Exit();
    }
};

struct Source : implements<Source, IFrameworkViewSource> {
    IFrameworkView CreateView() { return make<View>(); }
};

int __stdcall wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    winrt::init_apartment();
    CoreApplication::Run(make<Source>());
    return 0;
}
