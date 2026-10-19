/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  The application side of the port: the CoreApplication view that SDL's
  main function runs inside, and what the video driver needs to know about
  it. C++/WinRT; only the w10m sources include this.

  Everything here lives on one thread, the view's: CoreApplication calls
  the view there, SDL_RunApp's main function runs there (from
  IFrameworkView::Run), and the CoreWindow's events are dispatched there
  when the video driver pumps them.
*/

#ifndef SDL_w10m_h_
#define SDL_w10m_h_

#include "SDL_internal.h"

#include <unknwn.h>
#include <winrt/Windows.ApplicationModel.Core.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.UI.Core.h>

namespace w10m {

// The view's CoreWindow, once CoreApplication has handed it over.
winrt::Windows::UI::Core::CoreWindow &Window();
bool HasWindow();

// DIPs to physical pixels, as the display reports it.
float RawPixelsPerViewPixel();

// Size of the window in DIPs.
winrt::Windows::Foundation::Size WindowSizeDips();

// Write a line to the shell's log (SDL_Log goes there too).
void Log(const char *fmt, ...);

} // namespace w10m

extern "C" {
// Called by the video driver when it has an SDL window bound to the
// CoreWindow, so the app side can route events to it.
void W10M_SetSDLWindow(SDL_Window *window);
SDL_Window *W10M_GetSDLWindow(void);
void W10M_PumpEvents(void);

// The application has done what it does before a suspension (saved): the
// phone may suspend it now. Without this, it is suspended a few seconds
// after the background event regardless.
void SDL_W10M_FinishSuspend(void);

// Called from inside the Suspending event, on the main thread, after the
// background events have been queued: the application's chance to save
// before the phone suspends it. Returning true says it has, and the
// suspension goes ahead at once. It has to be here: Direct3D handles the
// same event after this, on the same thread, and holds it until the
// suspension is over -- the queued events reach the application only after
// a resume.
void SDL_W10M_SetSuspendHook(bool (*hook)(void));

// Testing from the PC: a touch as the screen would send it -- phase 0 down,
// 1 move, 2 up; x and y 0..1 of the window. On the main thread.
void SDL_W10M_InjectTouch(int phase, float x, float y);

// When the CoreWindow's events were last dispatched (GetTickCount64), for an
// application that must make sure they keep being dispatched while it is
// busy: SDL_PumpEvents is the way to do it, on the main function's thread.
uint64_t SDL_W10M_LastPumpTicks(void);
}

#endif // SDL_w10m_h_
