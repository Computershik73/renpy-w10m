/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  SDL_RunApp: the CoreApplication view the application's main function runs
  inside, and the application lifecycle (suspend, resume, the back button).

  This is the shape SDL 2's WinRT port had (SDL_winrtapp_direct3d.cpp), in
  C++/WinRT instead of C++/CX: the main function is called from the view's
  Run(), on the view's thread, and the CoreWindow's events are dispatched
  on that same thread whenever SDL pumps events.
*/

#include "SDL_internal.h"

#ifdef SDL_PLATFORM_W10M

#include "SDL_w10m.h"

// SDL's internal headers have no C++ linkage of their own.
extern "C" {
#include "../../events/SDL_events_c.h"
#include "../../events/SDL_keyboard_c.h"
#include "../../main/SDL_main_callbacks.h"
#include "../../video/SDL_sysvideo.h"
}

#include <winrt/Windows.ApplicationModel.h>
#include <winrt/Windows.ApplicationModel.Activation.h>
#include <winrt/Windows.Foundation.Metadata.h>
#include <winrt/Windows.Graphics.Display.h>
#include <winrt/Windows.UI.Core.h>

#include <atomic>
#include <mutex>
#include <thread>

using namespace winrt;
using namespace winrt::Windows::ApplicationModel;
using namespace winrt::Windows::ApplicationModel::Activation;
using namespace winrt::Windows::ApplicationModel::Core;
using namespace winrt::Windows::Foundation;
using namespace winrt::Windows::UI::Core;

namespace {

SDL_main_func g_main = nullptr;
int g_argc = 0;
char **g_argv = nullptr;
int g_exit_code = 0;

CoreWindow g_window{ nullptr };
SDL_Window *g_sdl_window = nullptr;
bool g_main_returned = false;

// Suspension. The phone suspends the app as soon as the Suspending handler
// returns, unless it holds a deferral -- and the game, which has to save
// first, only sees the background event after the handler has returned. So
// the deferral is held until the application says it is ready
// (SDL_W10M_FinishSuspend) or, at the latest, a little before the phone's
// own deadline (about five seconds), when it would end the app instead.
std::mutex g_suspend_lock;
SuspendingDeferral g_deferral{ nullptr };
uint64_t g_suspend_generation = 0;

// When the window's events were last dispatched (SDL_W10M_LastPumpTicks).
std::atomic<uint64_t> g_last_pump{ 0 };

// The application's own work before a suspension (SDL_W10M_SetSuspendHook).
bool (*g_suspend_hook)(void) = nullptr;
const DWORD SUSPEND_WATCHDOG_MS = 3500;

void CompleteSuspend(const char *why)
{
    std::lock_guard<std::mutex> lock(g_suspend_lock);
    if (g_deferral) {
        try {
            g_deferral.Complete();
            SDL_Log("w10m: suspension released (%s)", why);
        } catch (hresult_error const &e) {
            SDL_Log("w10m: suspension not released (%s): 0x%08x", why, (unsigned)e.code());
        }
        g_deferral = nullptr;
    }
}

// The back button, as a key: SDL_SCANCODE_AC_BACK, which is what SDL sends
// for it on Android and what Ren'Py already answers there.
void SendBack()
{
    SDL_SendKeyboardKey(0, SDL_GLOBAL_KEYBOARD_ID, 0, SDL_SCANCODE_AC_BACK, true);
    SDL_SendKeyboardKey(0, SDL_GLOBAL_KEYBOARD_ID, 0, SDL_SCANCODE_AC_BACK, false);
}

struct View : implements<View, IFrameworkView>
{
    void Initialize(CoreApplicationView const &view)
    {
        view.Activated({ this, &View::OnActivated });

        // An exception out of either handler is the end of the app: the
        // system fails fast on it, past any crash filter and without a word.
        CoreApplication::Suspending([](IInspectable const &, SuspendingEventArgs const &args) {
            try {
                OnSuspending(args);
            } catch (hresult_error const &e) {
                SDL_Log("w10m: suspending failed: 0x%08x %ls", (unsigned)e.code(), e.message().c_str());
            } catch (std::exception const &e) {
                SDL_Log("w10m: suspending failed: %s", e.what());
            }
        });

        CoreApplication::Resuming([](IInspectable const &, IInspectable const &) {
            try {
                // The time suspended is not a stall of the main thread.
                g_last_pump.store(GetTickCount64());
                SDL_Log("w10m: resuming");
                SDL_OnApplicationWillEnterForeground();
                SDL_OnApplicationDidEnterForeground();
            } catch (hresult_error const &e) {
                SDL_Log("w10m: resuming failed: 0x%08x %ls", (unsigned)e.code(), e.message().c_str());
            }
        });
    }

    static void OnSuspending(SuspendingEventArgs const &args)
    {
        SDL_Log("w10m: suspending");

        uint64_t generation;
        DWORD wait = SUSPEND_WATCHDOG_MS;
        {
            std::lock_guard<std::mutex> lock(g_suspend_lock);
            if (g_deferral) {
                g_deferral.Complete();
            }
            g_deferral = args.SuspendingOperation().GetDeferral();
            generation = ++g_suspend_generation;

            // The phone's own deadline, less half a second: saving a game
            // (with its screenshot) takes a few seconds on a phone.
            auto left = args.SuspendingOperation().Deadline() - winrt::clock::now();
            auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(left).count() - 500;
            if (ms > 1000 && ms < 30000) {
                wait = (DWORD)ms;
            }
        }
        SDL_Log("w10m: the game has %lu ms to get ready", (unsigned long)wait);
        std::thread([generation, wait]() {
            Sleep(wait);
            bool current;
            {
                std::lock_guard<std::mutex> lock(g_suspend_lock);
                current = generation == g_suspend_generation;
            }
            if (current) {
                CompleteSuspend("watchdog");
            }
        }).detach();

        SDL_OnApplicationWillEnterBackground();
        SDL_OnApplicationDidEnterBackground();

        // The application gets ready here, in the handler, or not at
        // all: Direct3D has a Suspending handler of its own, after this
        // one on the same thread -- the application's main thread --
        // and it waits for the suspension to be over. The background
        // events above reach the application only after a resume.
        if (g_suspend_hook) {
            bool ready = g_suspend_hook();
            SDL_Log("w10m: suspending: the application %s", ready ? "has saved" : "did not save");
            if (ready) {
                CompleteSuspend("the application is ready");
            }
        }
    }

    void SetWindow(CoreWindow const &window)
    {
        g_window = window;

        try {
            auto navigation = SystemNavigationManager::GetForCurrentView();
            navigation.BackRequested([](IInspectable const &, BackRequestedEventArgs const &args) {
                // Handled: the system would otherwise end the app. The game
                // decides what back means, and quits by returning from main.
                args.Handled(true);
                SendBack();
            });
        } catch (hresult_error const &e) {
            SDL_Log("w10m: no back button events: 0x%08x", (unsigned)e.code());
        }

        window.Closed([](CoreWindow const &, CoreWindowEventArgs const &) {
            SDL_Log("w10m: window closed");
            SDL_SendQuit();
        });
    }

    void Load(hstring const &) {}

    void Run()
    {
        // The window is activated now, not when its Activated event comes
        // round: that event may not be queued yet, and the main function may
        // not pump events for a long while (a game loading its scripts). A
        // window that is not activated within some seconds of the launch has
        // its app ended by the phone, with nothing in any log.
        g_window.Activate();
        g_window.Dispatcher().ProcessEvents(CoreProcessEventsOption::ProcessAllIfPresent);

        g_exit_code = SDL_CallMainFunction(g_argc, g_argv, g_main);
        g_main_returned = true;
        SDL_Log("w10m: main returned %d", g_exit_code);
    }

    void Uninitialize() {}

    void OnActivated(CoreApplicationView const &, IActivatedEventArgs const &)
    {
        CoreWindow::GetForCurrentThread().Activate();
    }
};

struct ViewSource : implements<ViewSource, IFrameworkViewSource>
{
    IFrameworkView CreateView()
    {
        return make<View>();
    }
};

} // namespace

namespace w10m {

CoreWindow &Window()
{
    return g_window;
}

bool HasWindow()
{
    return g_window != nullptr;
}

float RawPixelsPerViewPixel()
{
    try {
        auto info = winrt::Windows::Graphics::Display::DisplayInformation::GetForCurrentView();
        double raw = info.RawPixelsPerViewPixel();
        if (raw > 0.0) {
            return (float)raw;
        }
        return info.LogicalDpi() / 96.0f;
    } catch (hresult_error const &) {
        return 1.0f;
    }
}

Size WindowSizeDips()
{
    if (!g_window) {
        return Size{ 0, 0 };
    }
    Rect bounds = g_window.Bounds();
    return Size{ bounds.Width, bounds.Height };
}

void Log(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    SDL_LogMessageV(SDL_LOG_CATEGORY_APPLICATION, SDL_LOG_PRIORITY_INFO, fmt, ap);
    va_end(ap);
}

} // namespace w10m

extern "C" {

void W10M_SetSDLWindow(SDL_Window *window)
{
    g_sdl_window = window;
}

SDL_Window *W10M_GetSDLWindow(void)
{
    return g_sdl_window;
}

void SDL_W10M_FinishSuspend(void)
{
    CompleteSuspend("the application is ready");
}

uint64_t SDL_W10M_LastPumpTicks(void)
{
    return g_last_pump.load();
}

// Whether the main thread is inside ProcessEvents, dispatching: then a pump
// is a nested call, which the dispatcher refuses with an exception. It
// happens when a handler runs the application's code -- the suspend hook,
// saving the game -- and that code pumps, or the shell's heartbeat pumps for
// it from a pending call. An exception thrown there would unwind through the
// interpreter, which cannot survive it (the GIL stayed taken, and the app
// hung at its next resume).
static bool g_dispatching = false;

void W10M_PumpEvents(void)
{
    g_last_pump.store(GetTickCount64());
    if (!g_window || g_dispatching) {
        return;
    }

    g_dispatching = true;
    try {
        g_window.Dispatcher().ProcessEvents(CoreProcessEventsOption::ProcessAllIfPresent);
    } catch (hresult_error const &e) {
        SDL_Log("w10m: dispatching events failed: 0x%08x", (unsigned)e.code());
    }
    g_dispatching = false;
}

void SDL_W10M_SetSuspendHook(bool (*hook)(void))
{
    g_suspend_hook = hook;
}

int SDL_RunApp(int argc, char *argv[], SDL_main_func mainFunction, void *reserved)
{
    (void)reserved;

    static char *default_argv[] = { (char *)"SDL_app", nullptr };
    if (!argv) {
        argc = 1;
        argv = default_argv;
    }

    g_main = mainFunction;
    g_argc = argc;
    g_argv = argv;

    // CoreApplication::Run wants the calling thread in the multithreaded
    // apartment; without it, it fails at once. An application that has
    // already initialised COM on this thread has done the same.
    try {
        winrt::init_apartment();
    } catch (hresult_error const &) {
    }

    try {
        CoreApplication::Run(make<ViewSource>());
    } catch (hresult_error const &e) {
        SDL_Log("w10m: CoreApplication::Run failed: 0x%08x %ls", (unsigned)e.code(), e.message().c_str());
        return -1;
    }

    return g_exit_code;
}

} // extern "C"

#endif // SDL_PLATFORM_W10M
