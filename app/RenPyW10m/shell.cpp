// Ren'Py for Windows 10 Mobile: the executable.
//
// wWinMain hands the process to SDL (SDL_RunApp, sdl3-w10m), which makes the
// CoreApplication view and calls renpy_main on the view's thread. That
// starts the embedded CPython -- statically linked, with every module Ren'Py
// needs built in -- and runs w10m_main, which picks the game and starts
// renpy.py. Ren'Py's own loop then runs on this thread until it quits.
//
// Everything that goes wrong before Ren'Py has a log of its own lands in
// LocalState\renpy-w10m.log: the paths, the interpreter starting, Python's
// stderr (tracebacks), and the address of a crash.

#include <windows.h>
#include <io.h>
#include <share.h>

#include <winrt/Windows.ApplicationModel.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Storage.h>

#include <SDL3/SDL.h>
#define SDL_MAIN_NOIMPL
#include <SDL3/SDL_main.h>

#include <Python.h>

#include "importer.h"

#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <string>
#include <thread>

extern "C" {
void init_librenpy(void);
void SDL_W10M_FinishSuspend(void);
uint64_t SDL_W10M_LastPumpTicks(void);
void W10M_PumpEvents(void);
}

namespace {

std::wstring g_install;
std::wstring g_local;
std::wstring g_temp;
std::string g_version;
std::wstring g_log_path;

// Opened, appended to and closed for every line: the Device Portal will
// not hand over a file that is held open for writing, and this one is
// wanted while the game runs.
void Log(const char *fmt, ...)
{
    if (g_log_path.empty()) {
        return;
    }
    FILE *f = _wfsopen(g_log_path.c_str(), L"a", _SH_DENYNO);
    if (!f) {
        return;
    }
    SYSTEMTIME t;
    GetLocalTime(&t);
    fprintf(f, "%02d:%02d:%02d.%03d ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}

// A crash: its code, where it happened as module+offset (for the linker
// map / PDB of that module), and the other modules' bases, once.
LONG WINAPI CrashFilter(EXCEPTION_POINTERS *ep)
{
    void *address = ep->ExceptionRecord->ExceptionAddress;
    HMODULE module = nullptr;
    wchar_t name[MAX_PATH] = L"?";
    if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCWSTR)address, &module)) {
        GetModuleFileNameW(module, name, MAX_PATH);
    }
    Log("CRASH 0x%08lx at %p = %ls+0x%lx", ep->ExceptionRecord->ExceptionCode, address, name,
        (unsigned long)((char *)address - (char *)module));
    if (ep->ExceptionRecord->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && ep->ExceptionRecord->NumberParameters >= 2) {
        Log("      %s address %p", ep->ExceptionRecord->ExceptionInformation[0] ? "writing" : "reading",
            (void *)ep->ExceptionRecord->ExceptionInformation[1]);
    }
#if defined(_M_ARM)
    CONTEXT *c = ep->ContextRecord;
    Log("      pc=%08lx lr=%08lx sp=%08lx r0=%08lx r1=%08lx r2=%08lx r3=%08lx", c->Pc, c->Lr, c->Sp, c->R0, c->R1,
        c->R2, c->R3);
#endif
    return EXCEPTION_CONTINUE_SEARCH;
}

void SDLCALL SdlLog(void *, int category, SDL_LogPriority priority, const char *message)
{
    Log("SDL: %s", message);
}

std::string Utf8(const std::wstring &w)
{
    if (w.empty()) {
        return {};
    }
    int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s(n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), s.data(), n, nullptr, nullptr);
    return s;
}

// _renpy_w10m: what Ren'Py and w10m_main need from the shell.

PyObject *W10mFinishSuspend(PyObject *, PyObject *)
{
    Py_BEGIN_ALLOW_THREADS
    SDL_W10M_FinishSuspend();
    Py_END_ALLOW_THREADS
    Py_RETURN_NONE;
}

PyObject *W10mOpenUrl(PyObject *, PyObject *args)
{
    const char *url;
    if (!PyArg_ParseTuple(args, "s", &url)) {
        return nullptr;
    }
    bool ok = SDL_OpenURL(url);
    if (!ok) {
        Log("open_url %s: %s", url, SDL_GetError());
    }
    return PyBool_FromLong(ok);
}

PyObject *W10mLog(PyObject *, PyObject *args)
{
    const char *text;
    if (!PyArg_ParseTuple(args, "s", &text)) {
        return nullptr;
    }
    Log("%s", text);
    Py_RETURN_NONE;
}

PyObject *W10mImportGame(PyObject *, PyObject *)
{
    return PyBool_FromLong(ImportStart());
}

PyObject *W10mImportStatus(PyObject *, PyObject *)
{
    ImportStatus s = ImportGetStatus();
    return Py_BuildValue("{s:s,s:s,s:s,s:s,s:i,s:i}", "state", s.state.c_str(), "name", s.name.c_str(), "path",
                         s.path.c_str(), "error", s.error.c_str(), "total", s.total, "done", s.done);
}

void ImportLog(const char *text)
{
    Log("%s", text);
}

PyMethodDef g_methods[] = {
    { "import_game", W10mImportGame, METH_NOARGS, "Picks a game's folder and copies it into LocalState\games." },
    { "import_status", W10mImportStatus, METH_NOARGS, "The progress of import_game, as a dict." },
    { "finish_suspend", W10mFinishSuspend, METH_NOARGS, "The game has saved; the phone may suspend it now." },
    { "open_url", W10mOpenUrl, METH_VARARGS, "Opens a URI with the phone's handler for it." },
    { "log", W10mLog, METH_VARARGS, "Writes a line to LocalState\\renpy-w10m.log." },
    { nullptr, nullptr, 0, nullptr },
};

PyModuleDef g_module = {
    PyModuleDef_HEAD_INIT, "_renpy_w10m", "The Windows 10 Mobile shell of Ren'Py.", -1, g_methods,
};

PyObject *PyInit__renpy_w10m(void)
{
    PyObject *m = PyModule_Create(&g_module);
    if (!m) {
        return nullptr;
    }
    PyModule_AddStringConstant(m, "install", Utf8(g_install).c_str());
    PyModule_AddStringConstant(m, "local", Utf8(g_local).c_str());
    PyModule_AddStringConstant(m, "temp", Utf8(g_temp).c_str());
    PyModule_AddStringConstant(m, "package_version", g_version.c_str());
    return m;
}

// The heartbeat. The phone ends an app whose window stops answering, and a
// game loading -- compiling its scripts on a first start, above all -- runs
// Python for many seconds without asking SDL for events. So while nobody
// has dispatched the window's events for a fifth of a second, a pending call
// asks the interpreter to do it between two bytecodes, on its own thread,
// which is the window's.
std::atomic<bool> g_heartbeat{ false };
std::atomic<bool> g_pump_pending{ false };

int PumpFromPython(void *)
{
    g_pump_pending = false;
    W10M_PumpEvents();
    return 0;
}

void Heartbeat()
{
    while (g_heartbeat) {
        Sleep(100);
        if (GetTickCount64() - SDL_W10M_LastPumpTicks() > 200 && !g_pump_pending.exchange(true)) {
            if (Py_AddPendingCall(PumpFromPython, nullptr) != 0) {
                g_pump_pending = false;
            }
        }
    }
}

// w10m_main.run(), which returns the exit status (SystemExit included).
int RunW10mMain()
{
    PyObject *module = PyImport_ImportModule("w10m_main");
    if (!module) {
        PyErr_Print();
        Log("w10m_main would not import; see python.txt");
        return 1;
    }
    PyObject *result = PyObject_CallMethod(module, "run", nullptr);
    Py_DECREF(module);
    if (!result) {
        PyErr_Print();
        Log("w10m_main.run failed; see python.txt");
        return 1;
    }
    int rv = PyLong_Check(result) ? (int)PyLong_AsLong(result) : 0;
    Py_DECREF(result);
    return rv;
}

bool Check(PyStatus status, const char *what)
{
    if (PyStatus_Exception(status)) {
        Log("%s failed: %s (%s)", what, status.err_msg ? status.err_msg : "?", status.func ? status.func : "?");
        return false;
    }
    return true;
}

// The environment Ren'Py and Python read. _wputenv_s, not
// SetEnvironmentVariableW: os.environ comes from the C runtime's copy.
void SetupEnvironment()
{
    _wputenv_s(L"RENPY_PLATFORM", L"uwp-arm");
    _wputenv_s(L"RENPY_W10M_INSTALL", g_install.c_str());
    _wputenv_s(L"RENPY_W10M_LOCAL", g_local.c_str());
    _wputenv_s(L"RENPY_W10M_TEMP", g_temp.c_str());
    _wputenv_s(L"TEMP", g_temp.c_str());
    _wputenv_s(L"TMP", g_temp.c_str());
    // Whatever expands ~ ends up in the app's own storage.
    _wputenv_s(L"USERPROFILE", g_local.c_str());
    _wputenv_s(L"HOME", g_local.c_str());
}

int RenPyMain(int argc, char *argv[])
{
    SDL_SetLogOutputFunction(SdlLog, nullptr);
    ImportSetLog(ImportLog);

    // Python's sys.stdout and sys.stderr: a file. Ren'Py writes its own
    // log.txt besides; this one has what happens before and around it.
    std::wstring out = g_local + L"\\python.txt";
    if (_wfreopen(out.c_str(), L"w", stdout)) {
        _dup2(_fileno(stdout), 1);
        _dup2(_fileno(stdout), 2);
    }

    SetupEnvironment();

    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    if (!Check(Py_PreInitialize(&pre), "Py_PreInitialize")) {
        return 1;
    }

    init_librenpy();
    PyImport_AppendInittab("_renpy_w10m", PyInit__renpy_w10m);

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    std::wstring lib = g_install + L"\\lib\\python3.12";
    config.module_search_paths_set = 1;
    bool ok = Check(PyConfig_SetString(&config, &config.home, g_install.c_str()), "home") &&
              Check(PyConfig_SetString(&config, &config.program_name, L"renpy"), "program_name") &&
              Check(PyWideStringList_Append(&config.module_search_paths, lib.c_str()), "path") &&
              Check(PyWideStringList_Append(&config.module_search_paths, (lib + L"\\site-packages").c_str()), "path") &&
              Check(PyWideStringList_Append(&config.module_search_paths, g_install.c_str()), "path");
    if (!ok) {
        return 1;
    }
    // The install directory is read-only, and everything there is
    // compiled already.
    config.write_bytecode = 0;
    config.buffered_stdio = 0;
    config.install_signal_handlers = 0;
    config.parse_argv = 0;
    // site is imported by w10m_main, where a failure leaves a traceback in
    // python.txt; here it would leave only "Failed to import the site module".
    config.site_import = 0;
    wchar_t *py_argv[] = { (wchar_t *)L"renpy" };
    PyConfig_SetArgv(&config, 1, py_argv);

    DWORD t0 = GetTickCount();
    Log("Python starting");
    if (!Check(Py_InitializeFromConfig(&config), "Py_InitializeFromConfig")) {
        PyConfig_Clear(&config);
        return 1;
    }
    PyConfig_Clear(&config);
    Log("Python %s up in %lu ms", Py_GetVersion(), GetTickCount() - t0);

    g_heartbeat = true;
    std::thread heartbeat(Heartbeat);

    int rv = RunW10mMain();
    Log("Ren'Py returned %d", rv);

    // The heartbeat stops before the interpreter is finalised: a pending
    // call added to an interpreter on its way out crashed the exit.
    g_heartbeat = false;
    heartbeat.join();

    if (Py_FinalizeEx() < 0) {
        Log("Python's finalization reported an error");
    }
    return rv;
}

} // namespace

int __stdcall wWinMain(HINSTANCE, HINSTANCE, PWSTR, int)
{
    try {
        g_install = winrt::Windows::ApplicationModel::Package::Current().InstalledLocation().Path();
        auto data = winrt::Windows::Storage::ApplicationData::Current();
        g_local = data.LocalFolder().Path();
        g_temp = data.TemporaryFolder().Path();
        auto v = winrt::Windows::ApplicationModel::Package::Current().Id().Version();
        g_version = std::to_string(v.Major) + "." + std::to_string(v.Minor) + "." + std::to_string(v.Build) + "." +
                    std::to_string(v.Revision);
    } catch (winrt::hresult_error const &) {
    }

    g_log_path = g_local + L"\\renpy-w10m.log";
    _wremove(g_log_path.c_str());
    SetUnhandledExceptionFilter(CrashFilter);
    Log("Ren'Py for Windows 10 Mobile, package %s", g_version.c_str());
    Log("install %ls", g_install.c_str());
    Log("local   %ls", g_local.c_str());

    static char *argv[] = { (char *)"renpy", nullptr };
    int rv = SDL_RunApp(1, argv, RenPyMain, nullptr);
    Log("exit %d", rv);
    return rv;
}
