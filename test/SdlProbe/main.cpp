/*
  SdlProbe: SDL 3 on Windows 10 Mobile, alone.

  A window, an OpenGL ES context through ANGLE, a colour that follows the
  finger, and every event written to LocalState\sdlprobe.log. The back
  button quits.
*/

#include <SDL3/SDL.h>
#include <SDL3/SDL_opengles2.h>
#define SDL_MAIN_NOIMPL
#include <SDL3/SDL_main.h>

#include <stdio.h>
#include <string>

static FILE *g_log;

static void SDLCALL log_output(void *userdata, int category, SDL_LogPriority priority, const char *message)
{
    if (g_log) {
        fprintf(g_log, "%llu %s\n", (unsigned long long)SDL_GetTicks(), message);
        fflush(g_log);
    }
}

static int probe_main(int argc, char *argv[])
{
    char *pref = SDL_GetPrefPath("", "");
    if (pref) {
        char path[1024];
        SDL_snprintf(path, sizeof(path), "%ssdlprobe.log", pref);
        g_log = fopen(path, "w");
    }
    SDL_SetLogOutputFunction(log_output, NULL);
    SDL_Log("SdlProbe starting; base=%s pref=%s", SDL_GetBasePath(), pref);

    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_AUDIO | SDL_INIT_EVENTS)) {
        SDL_Log("SDL_Init: %s", SDL_GetError());
        return 1;
    }
    SDL_Log("video driver %s, audio driver %s", SDL_GetCurrentVideoDriver(), SDL_GetCurrentAudioDriver());

    const char *locales = "";
    int nloc = 0;
    SDL_Locale **loc = SDL_GetPreferredLocales(&nloc);
    if (loc && nloc > 0) {
        SDL_Log("locale %s_%s (%d)", loc[0]->language, loc[0]->country ? loc[0]->country : "", nloc);
    }
    SDL_free(loc);
    (void)locales;

    SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_ES);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
    SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0);

    SDL_Window *window = SDL_CreateWindow("SdlProbe", 1280, 720, SDL_WINDOW_OPENGL | SDL_WINDOW_FULLSCREEN);
    if (!window) {
        SDL_Log("SDL_CreateWindow: %s", SDL_GetError());
        return 1;
    }
    SDL_GLContext gl = SDL_GL_CreateContext(window);
    if (!gl) {
        SDL_Log("SDL_GL_CreateContext: %s", SDL_GetError());
        return 1;
    }
    SDL_GL_SetSwapInterval(1);

    PFNGLCLEARCOLORPROC glClearColor_ = (PFNGLCLEARCOLORPROC)SDL_GL_GetProcAddress("glClearColor");
    PFNGLCLEARPROC glClear_ = (PFNGLCLEARPROC)SDL_GL_GetProcAddress("glClear");
    PFNGLGETSTRINGPROC glGetString_ = (PFNGLGETSTRINGPROC)SDL_GL_GetProcAddress("glGetString");
    PFNGLVIEWPORTPROC glViewport_ = (PFNGLVIEWPORTPROC)SDL_GL_GetProcAddress("glViewport");
    if (!glClearColor_ || !glClear_ || !glGetString_) {
        SDL_Log("GL functions missing");
        return 1;
    }
    SDL_Log("GL_VERSION %s", glGetString_(GL_VERSION));
    SDL_Log("GL_RENDERER %s", glGetString_(GL_RENDERER));
    SDL_Log("GL_SHADING_LANGUAGE_VERSION %s", glGetString_(GL_SHADING_LANGUAGE_VERSION));
    SDL_Log("GL_EXTENSIONS %s", glGetString_(GL_EXTENSIONS));

    int w, h;
    SDL_GetWindowSizeInPixels(window, &w, &h);
    SDL_Log("window in pixels %dx%d", w, h);

    float r = 0.1f, g = 0.2f, b = 0.4f;
    bool running = true;
    Uint64 frames = 0, start = SDL_GetTicks();

    while (running) {
        SDL_Event ev;
        while (SDL_PollEvent(&ev)) {
            switch (ev.type) {
            case SDL_EVENT_QUIT:
                SDL_Log("quit");
                running = false;
                break;
            case SDL_EVENT_KEY_DOWN:
                SDL_Log("key down %s", SDL_GetScancodeName(ev.key.scancode));
                if (ev.key.scancode == SDL_SCANCODE_AC_BACK) {
                    running = false;
                }
                break;
            case SDL_EVENT_FINGER_DOWN:
                SDL_Log("finger down %.3f %.3f", ev.tfinger.x, ev.tfinger.y);
                break;
            case SDL_EVENT_FINGER_MOTION:
                r = ev.tfinger.x;
                g = ev.tfinger.y;
                break;
            case SDL_EVENT_MOUSE_BUTTON_DOWN:
                SDL_Log("mouse down %.0f %.0f (id %u)", ev.button.x, ev.button.y, (unsigned)ev.button.which);
                break;
            case SDL_EVENT_WINDOW_RESIZED:
                SDL_Log("resized %dx%d", ev.window.data1, ev.window.data2);
                SDL_GetWindowSizeInPixels(window, &w, &h);
                break;
            case SDL_EVENT_WILL_ENTER_BACKGROUND:
            case SDL_EVENT_DID_ENTER_FOREGROUND:
            case SDL_EVENT_WINDOW_FOCUS_GAINED:
            case SDL_EVENT_WINDOW_FOCUS_LOST:
            case SDL_EVENT_WINDOW_MINIMIZED:
            case SDL_EVENT_WINDOW_RESTORED:
                SDL_Log("event 0x%x", ev.type);
                break;
            default:
                break;
            }
        }

        glViewport_(0, 0, w, h);
        glClearColor_(r, g, b, 1.0f);
        glClear_(GL_COLOR_BUFFER_BIT);
        if (!SDL_GL_SwapWindow(window)) {
            SDL_Log("swap: %s", SDL_GetError());
            break;
        }
        frames++;
        if (frames == 300) {
            SDL_Log("300 frames in %llu ms", (unsigned long long)(SDL_GetTicks() - start));
        }
    }

    SDL_GL_DestroyContext(gl);
    SDL_DestroyWindow(window);
    SDL_Quit();
    SDL_Log("done");
    if (g_log) {
        fclose(g_log);
    }
    return 0;
}

#include <windows.h>

#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Storage.h>

// The earliest log there can be: opened before SDL, with the app's own
// LocalState path, and kept for the crash filter below.
static FILE *g_early;

static LONG WINAPI crash_filter(EXCEPTION_POINTERS *ep)
{
    FILE *logs[] = { g_early, g_log };
    for (FILE *f : logs) {
        if (f) {
            fprintf(f, "CRASH code=0x%08lx address=%p exe=%p\n", ep->ExceptionRecord->ExceptionCode,
                    ep->ExceptionRecord->ExceptionAddress, (void *)GetModuleHandleW(NULL));
            fflush(f);
        }
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

int __stdcall wWinMain(HINSTANCE instance, HINSTANCE prev, PWSTR cmd, int show)
{
    try {
        std::wstring local(winrt::Windows::Storage::ApplicationData::Current().LocalFolder().Path());
        g_early = _wfopen((local + L"\\early.txt").c_str(), L"w");
    } catch (...) {
    }
    SetUnhandledExceptionFilter(crash_filter);
    g_log = g_early;
    SDL_SetLogOutputFunction(log_output, NULL);
    if (g_early) {
        fprintf(g_early, "wWinMain reached\n");
        fflush(g_early);
    }
    int rv = SDL_RunApp(0, NULL, probe_main, NULL);
    if (g_early) {
        fprintf(g_early, "SDL_RunApp returned %d\n", rv);
        fclose(g_early);
    }
    return rv;
}
