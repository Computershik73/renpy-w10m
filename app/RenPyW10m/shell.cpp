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
#include <winrt/Windows.System.h>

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
void SDL_W10M_SetSuspendHook(bool (*hook)(void));
void SDL_W10M_InjectTouch(int phase, float x, float y);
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

// An address as module+offset, for the linker map / PDB of that module.
std::string Describe(const void *address)
{
    HMODULE module = nullptr;
    wchar_t path[MAX_PATH] = L"?";
    if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                           (LPCWSTR)address, &module)) {
        GetModuleFileNameW(module, path, MAX_PATH);
    }
    const wchar_t *name = wcsrchr(path, L'\\');
    name = name ? name + 1 : path;
    char rv[MAX_PATH + 32];
    snprintf(rv, sizeof(rv), "%ls+0x%lx", name, (unsigned long)((const char *)address - (const char *)module));
    return rv;
}

// A crash: its code, where it happened as module+offset, and the registers.
LONG WINAPI CrashFilter(EXCEPTION_POINTERS *ep)
{
    void *address = ep->ExceptionRecord->ExceptionAddress;
    Log("CRASH 0x%08lx at %p = %s", ep->ExceptionRecord->ExceptionCode, address, Describe(address).c_str());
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

// The phone ends an app that goes over its memory limit without a word to
// it or to any log, so the limit is written down, and the usage each time it
// climbs a level (medium, high, over the limit).
const char *MemoryLevel(winrt::Windows::System::AppMemoryUsageLevel level)
{
    using winrt::Windows::System::AppMemoryUsageLevel;
    switch (level) {
    case AppMemoryUsageLevel::Low:
        return "low";
    case AppMemoryUsageLevel::Medium:
        return "medium";
    case AppMemoryUsageLevel::High:
        return "high";
    case AppMemoryUsageLevel::OverLimit:
        return "OVER THE LIMIT";
    }
    return "?";
}

void WatchMemory()
{
    using winrt::Windows::System::AppMemoryUsageLimitChangingEventArgs;
    using winrt::Windows::System::MemoryManager;

    try {
        Log("memory: limit %llu MB, using %llu MB", MemoryManager::AppMemoryUsageLimit() >> 20,
            MemoryManager::AppMemoryUsage() >> 20);
        MemoryManager::AppMemoryUsageIncreased([](auto const &, auto const &) {
            Log("memory: %s, using %llu MB of %llu MB", MemoryLevel(MemoryManager::AppMemoryUsageLevel()),
                MemoryManager::AppMemoryUsage() >> 20, MemoryManager::AppMemoryUsageLimit() >> 20);
        });
        MemoryManager::AppMemoryUsageLimitChanging([](auto const &, AppMemoryUsageLimitChangingEventArgs const &args) {
            Log("memory: the limit goes from %llu MB to %llu MB", args.OldLimit() >> 20, args.NewLimit() >> 20);
        });
    } catch (winrt::hresult_error const &e) {
        Log("memory: no MemoryManager (0x%08x)", (unsigned)e.code());
    }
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

// What Ren'Py does before a suspension (on_suspend), run from inside the
// Suspending event (SDL_W10M_SetSuspendHook). Not when the heartbeat
// dispatched the event: then Ren'Py is somewhere in the middle of its work
// (loading, most likely), not between two interactions, and gets the
// background event later, as before.
PyObject *g_suspend_callback = nullptr;
bool g_heartbeat_pumping = false;

bool RunSuspendCallback()
{
    if (g_heartbeat_pumping || !g_suspend_callback || !Py_IsInitialized()) {
        return false;
    }

    PyGILState_STATE gil = PyGILState_Ensure();
    PyObject *result = PyObject_CallNoArgs(g_suspend_callback);
    bool ready = result && PyObject_IsTrue(result);
    if (!result) {
        PyErr_Print();
    }
    Py_XDECREF(result);
    PyGILState_Release(gil);
    return ready;
}

PyObject *W10mOnSuspend(PyObject *, PyObject *args)
{
    PyObject *callback;
    if (!PyArg_ParseTuple(args, "O", &callback)) {
        return nullptr;
    }
    Py_XDECREF(g_suspend_callback);
    g_suspend_callback = nullptr;
    if (callback != Py_None) {
        Py_INCREF(callback);
        g_suspend_callback = callback;
    }
    Py_RETURN_NONE;
}

PyObject *W10mMemory(PyObject *, PyObject *)
{
    unsigned long long usage = 0, limit = 0;
    try {
        usage = winrt::Windows::System::MemoryManager::AppMemoryUsage();
        limit = winrt::Windows::System::MemoryManager::AppMemoryUsageLimit();
    } catch (winrt::hresult_error const &) {
    }
    return Py_BuildValue("(KK)", usage, limit);
}

PyObject *W10mInjectTouch(PyObject *, PyObject *args)
{
    int phase;
    float x, y;
    if (!PyArg_ParseTuple(args, "iff", &phase, &x, &y)) {
        return nullptr;
    }
    SDL_W10M_InjectTouch(phase, x, y);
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
    { "on_suspend", W10mOnSuspend, METH_VARARGS,
      "Sets the callable run when the phone suspends the app; it returns True once the game is saved." },
    { "open_url", W10mOpenUrl, METH_VARARGS, "Opens a URI with the phone's handler for it." },
    { "memory", W10mMemory, METH_NOARGS,
      "(usage, limit): the app's memory and what the phone allows it, in bytes; (0, 0) if unknown." },
    { "inject_touch", W10mInjectTouch, METH_VARARGS,
      "Testing: a touch as the screen would send it -- phase (0 down, 1 move, 2 up), x, y (0..1)." },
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
    g_heartbeat_pumping = true;
    W10M_PumpEvents();
    g_heartbeat_pumping = false;
    return 0;
}

// The main thread (the window's), for the heartbeat to look at when it
// stops dispatching events altogether: blocked outside the interpreter,
// where no pending call reaches it.
HANDLE g_main_thread = nullptr;

typedef DWORD(WINAPI *SuspendThreadFn)(HANDLE);
typedef BOOL(WINAPI *GetThreadContextFn)(HANDLE, CONTEXT *);

// Where the main thread is, as module+offset of its pc and lr. The two
// functions are in kernelbase but not declared for the app partition, so
// they are looked up rather than imported.
void SampleMainThread(uint64_t stalled)
{
    static SuspendThreadFn suspend = nullptr;
    static GetThreadContextFn get_context = nullptr;
    static bool looked = false;
    if (!looked) {
        looked = true;
        HMODULE kernelbase = nullptr;
        if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, L"kernelbase.dll", &kernelbase)) {
            suspend = (SuspendThreadFn)GetProcAddress(kernelbase, "SuspendThread");
            get_context = (GetThreadContextFn)GetProcAddress(kernelbase, "GetThreadContext");
        }
        if (!suspend || !get_context) {
            Log("heartbeat: cannot look at the main thread");
        }
    }
    if (!suspend || !get_context || !g_main_thread) {
        return;
    }

#if defined(_M_ARM)
    CONTEXT c = {};
    c.ContextFlags = CONTEXT_CONTROL | CONTEXT_INTEGER;
    if (suspend(g_main_thread) == (DWORD)-1) {
        return;
    }
    BOOL ok = get_context(g_main_thread, &c);

    // Callers further up: words on the stack that look like Thumb return
    // addresses (odd, inside a loaded module). Some are stale, but the
    // chain of the wait is among them. Read while the thread is still
    // suspended, so the stack holds still.
    std::string callers;
    if (ok) {
        MEMORY_BASIC_INFORMATION mbi;
        if (VirtualQuery((void *)c.Sp, &mbi, sizeof(mbi))) {
            const uintptr_t *p = (const uintptr_t *)c.Sp;
            const uintptr_t *end = (const uintptr_t *)((char *)mbi.BaseAddress + mbi.RegionSize);
            int found = 0;
            for (int i = 0; p < end && i < 8192 && found < 40; p++, i++) {
                uintptr_t v = *p;
                HMODULE m;
                if ((v & 1) && GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS |
                                                      GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                                                  (LPCWSTR)v, &m)) {
                    callers += " ";
                    callers += Describe((void *)(v & ~(uintptr_t)1));
                    found++;
                }
            }
        }
    }
    ResumeThread(g_main_thread);

    if (ok) {
        Log("heartbeat: no events for %llu ms; main thread at %s, from %s", (unsigned long long)stalled,
            Describe((void *)c.Pc).c_str(), Describe((void *)c.Lr).c_str());
        Log("heartbeat: on its stack:%s", callers.c_str());
    }
#endif
}

void Heartbeat()
{
    int samples = 0;       // in this run, 120 at most
    int this_stall = 0;    // in the stall going on
    uint64_t last_sample = 0;

    while (g_heartbeat) {
        Sleep(100);
        uint64_t now = GetTickCount64();
        uint64_t stalled = now - SDL_W10M_LastPumpTicks();
        if (stalled > 200 && !g_pump_pending.exchange(true)) {
            if (Py_AddPendingCall(PumpFromPython, nullptr) != 0) {
                g_pump_pending = false;
            }
        }

        if (stalled <= 1000) {
            this_stall = 0;
            continue;
        }

        // A second without events is a stall worth knowing the place of:
        // three samples half a second apart, then one every 10 s for as long
        // as it lasts -- every stall, not just the first ones of a run, which
        // a slow start used up.
        uint64_t gap = this_stall < 3 ? 500 : 10000;
        if (SDL_W10M_LastPumpTicks() && samples < 120 && now - last_sample >= gap) {
            samples++;
            this_stall++;
            last_sample = now;
            SampleMainThread(stalled);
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

    DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &g_main_thread,
                    THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_QUERY_INFORMATION, FALSE, 0);
    Log("main thread %lu", GetCurrentThreadId());

    SDL_W10M_SetSuspendHook(RunSuspendCallback);

    g_heartbeat = true;
    std::thread heartbeat(Heartbeat);

    int rv = RunW10mMain();
    Log("Ren'Py returned %d", rv);

    // The heartbeat stops before the interpreter is finalised: a pending
    // call added to an interpreter on its way out crashed the exit.
    g_heartbeat = false;
    heartbeat.join();

    SDL_W10M_SetSuspendHook(nullptr);
    Py_CLEAR(g_suspend_callback);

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

    WatchMemory();

    static char *argv[] = { (char *)"renpy", nullptr };
    int rv = SDL_RunApp(1, argv, RenPyMain, nullptr);
    Log("exit %d", rv);
    return rv;
}
