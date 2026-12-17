/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  The video driver: one window, which is the view's CoreWindow, drawn with
  OpenGL ES through ANGLE for the Windows Store (Direct3D 11, down to
  feature level 9_3 for the Lumias), and the CoreWindow's input as SDL
  events.

  Sizes. SDL's window coordinates here are the drawable's pixels, as on
  Android: window size and size in pixels are the same, and touch and mouse
  positions are converted from the CoreWindow's DIPs to those pixels.
  ANGLE sizes its swap chain from the window's bounds and the display's
  logical DPI (InspectableNativeWindow.cpp, ConvertDipsToPixels), so this
  driver works the size out the same way.
*/

#include "SDL_internal.h"

#ifdef SDL_VIDEO_DRIVER_W10M

#include "../../core/w10m/SDL_w10m.h"

// SDL's internal headers have no C++ linkage of their own.
extern "C" {
#include "../SDL_sysvideo.h"
#include "../SDL_egl_c.h"
#include "../../events/SDL_events_c.h"
#include "../../events/SDL_keyboard_c.h"
#include "../../events/SDL_mouse_c.h"
#include "../../events/SDL_touch_c.h"
#include "../../events/SDL_windowevents_c.h"
#include "../../core/windows/SDL_windows.h"
}

#include <winrt/Windows.Devices.Input.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Foundation.Metadata.h>
#include <winrt/Windows.Graphics.Display.h>
#include <winrt/Windows.System.h>
#include <winrt/Windows.UI.Core.h>
#include <winrt/Windows.UI.Input.h>
#include <winrt/Windows.UI.Popups.h>
#include <winrt/Windows.UI.Text.Core.h>
#include <winrt/Windows.UI.ViewManagement.h>

#include <cmath>

using namespace winrt;
using namespace winrt::Windows::Foundation;
using namespace winrt::Windows::Foundation::Metadata;
using namespace winrt::Windows::Graphics::Display;
using namespace winrt::Windows::UI::Core;
using namespace winrt::Windows::UI::Input;
using namespace winrt::Windows::UI::ViewManagement;
using winrt::Windows::Devices::Input::PointerDeviceType;
using winrt::Windows::System::VirtualKey;

// ANGLE's EGL platform extension (EGL_ANGLE_platform_angle,
// EGL_ANGLE_platform_angle_d3d), as the Windows Store build defines it.
#ifndef EGL_PLATFORM_ANGLE_ANGLE
#define EGL_PLATFORM_ANGLE_ANGLE 0x3202
#define EGL_PLATFORM_ANGLE_TYPE_ANGLE 0x3203
#define EGL_PLATFORM_ANGLE_MAX_VERSION_MAJOR_ANGLE 0x3204
#define EGL_PLATFORM_ANGLE_MAX_VERSION_MINOR_ANGLE 0x3205
#define EGL_PLATFORM_ANGLE_TYPE_D3D11_ANGLE 0x3208
#define EGL_PLATFORM_ANGLE_DEVICE_TYPE_ANGLE 0x3209
#define EGL_PLATFORM_ANGLE_DEVICE_TYPE_WARP_ANGLE 0x320B
#endif
#ifndef EGL_PLATFORM_ANGLE_ENABLE_AUTOMATIC_TRIM_ANGLE
#define EGL_PLATFORM_ANGLE_ENABLE_AUTOMATIC_TRIM_ANGLE 0x320F
#endif

#define W10M_DRIVER_NAME "w10m"

// The hint: a factor the drawable is scaled by against the screen's pixels,
// for phones whose GPU cannot fill all of them at frame rate. 1 is every
// pixel; 0.5 a quarter of them.
#define SDL_HINT_W10M_RESOLUTION_SCALE "SDL_W10M_RESOLUTION_SCALE"

// The hint, for testing on a phone with a newer GPU: "fl9_3" caps the
// Direct3D device at feature level 9_3, which the Direct3D runtime then holds
// any GPU to -- the Lumia 550/650/950's level, OpenGL ES 2 only; "warp" draws
// with WARP, Direct3D's software rasteriser, instead of the GPU.
#define SDL_HINT_W10M_ANGLE_DEVICE "SDL_W10M_ANGLE_DEVICE"

struct SDL_WindowData
{
    EGLSurface egl_surface;
};

struct SDL_VideoData
{
    int unused;
};

namespace {

SDL_Window *g_window = nullptr;
float g_resolution_scale = 1.0f;
bool g_text_input = false;
// The text input context has the focus (see below): it delivers the text,
// and Backspace and Return as well.
bool g_edit_focused = false;

std::vector<event_token> g_tokens;
CoreWindow g_tokens_window{ nullptr };

// What ANGLE makes the swap chain: DIPs to pixels by the logical DPI.
float PixelsPerDip()
{
    float dpi = 96.0f;
    try {
        dpi = DisplayInformation::GetForCurrentView().LogicalDpi();
    } catch (hresult_error const &) {
    }
    return dpi / 96.0f * g_resolution_scale;
}

void PixelSize(int *w, int *h)
{
    Size dips = w10m::WindowSizeDips();
    float scale = PixelsPerDip();
    *w = (int)lround(dips.Width * scale);
    *h = (int)lround(dips.Height * scale);
}

SDL_DisplayOrientation CurrentOrientation()
{
    try {
        switch (DisplayInformation::GetForCurrentView().CurrentOrientation()) {
        case DisplayOrientations::Landscape:
            return SDL_ORIENTATION_LANDSCAPE;
        case DisplayOrientations::LandscapeFlipped:
            return SDL_ORIENTATION_LANDSCAPE_FLIPPED;
        case DisplayOrientations::Portrait:
            return SDL_ORIENTATION_PORTRAIT;
        case DisplayOrientations::PortraitFlipped:
            return SDL_ORIENTATION_PORTRAIT_FLIPPED;
        default:
            break;
        }
    } catch (hresult_error const &) {
    }
    return SDL_ORIENTATION_UNKNOWN;
}

SDL_DisplayOrientation NativeOrientation()
{
    try {
        if (DisplayInformation::GetForCurrentView().NativeOrientation() == DisplayOrientations::Landscape) {
            return SDL_ORIENTATION_LANDSCAPE;
        }
    } catch (hresult_error const &) {
    }
    return SDL_ORIENTATION_PORTRAIT;
}

// SDL_HINT_ORIENTATIONS ("LandscapeLeft LandscapeRight Portrait
// PortraitUpsideDown"), or, without it, the shape of the window asked for.
void ApplyOrientation(int w, int h)
{
    DisplayOrientations wanted = DisplayOrientations::None;
    const char *hint = SDL_GetHint(SDL_HINT_ORIENTATIONS);
    if (hint && *hint) {
        if (SDL_strstr(hint, "LandscapeLeft")) {
            wanted |= DisplayOrientations::Landscape;
        }
        if (SDL_strstr(hint, "LandscapeRight")) {
            wanted |= DisplayOrientations::LandscapeFlipped;
        }
        if (SDL_strstr(hint, "PortraitUpsideDown")) {
            wanted |= DisplayOrientations::PortraitFlipped;
        }
        if (SDL_strstr(hint, "Portrait")) {
            wanted |= DisplayOrientations::Portrait;
        }
    } else if (w > h) {
        wanted = DisplayOrientations::Landscape | DisplayOrientations::LandscapeFlipped;
    } else if (h > w) {
        wanted = DisplayOrientations::Portrait;
    }

    try {
        DisplayInformation::AutoRotationPreferences(wanted);
    } catch (hresult_error const &) {
    }
}

void SetFullscreen(bool on)
{
    try {
        if (ApiInformation::IsTypePresent(L"Windows.UI.ViewManagement.StatusBar")) {
            auto status = StatusBar::GetForCurrentView();
            if (on) {
                status.HideAsync();
            } else {
                status.ShowAsync();
            }
        }
    } catch (hresult_error const &e) {
        SDL_Log("w10m: the status bar stays: 0x%08x", (unsigned)e.code());
    }

    try {
        auto view = ApplicationView::GetForCurrentView();
        if (on) {
            // The navigation bar hides and comes back as an overlay on a
            // swipe, without the window changing size under the game.
            try {
                view.FullScreenSystemOverlayMode(FullScreenSystemOverlayMode::Standard);
            } catch (hresult_error const &) {
            }
            if (!view.TryEnterFullScreenMode()) {
                SDL_Log("w10m: the view kept its bars");
            }
        } else {
            view.ExitFullScreenMode();
        }
    } catch (hresult_error const &e) {
        SDL_Log("w10m: full screen refused: 0x%08x", (unsigned)e.code());
    }
}

void UpdateDisplayMode()
{
    SDL_VideoDevice *device = SDL_GetVideoDevice();
    if (!device || device->num_displays < 1) {
        return;
    }

    SDL_VideoDisplay *display = device->displays[0];

    // SDL keeps the pointer it is given for the current mode, so the mode
    // lives here, not on the stack. (The desktop mode is copied, and only
    // while no window is fullscreen -- which ours always is.)
    static SDL_DisplayMode current;
    SDL_zero(current);
    current.displayID = display->id;
    current.format = SDL_PIXELFORMAT_ARGB8888;
    PixelSize(&current.w, &current.h);
    current.pixel_density = 1.0f;
    current.refresh_rate = 60.0f;
    SDL_SetDesktopDisplayMode(display, &current);
    SDL_SetCurrentDisplayMode(display, &current);

    SDL_DisplayOrientation orientation = CurrentOrientation();
    if (orientation != display->current_orientation) {
        SDL_SendDisplayEvent(display, SDL_EVENT_DISPLAY_ORIENTATION, orientation, 0);
    }
}

void SendResize()
{
    UpdateDisplayMode();
    if (g_window) {
        int w, h;
        PixelSize(&w, &h);
        SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_RESIZED, w, h);
    }
}

// Keys: CoreWindow virtual keys to SDL scancodes.
SDL_Scancode ScancodeFor(VirtualKey key)
{
    int vk = (int)key;

    if (vk >= 'A' && vk <= 'Z') {
        return (SDL_Scancode)(SDL_SCANCODE_A + (vk - 'A'));
    }
    if (vk >= '1' && vk <= '9') {
        return (SDL_Scancode)(SDL_SCANCODE_1 + (vk - '1'));
    }
    if (vk == '0') {
        return SDL_SCANCODE_0;
    }
    if (vk >= 0x70 && vk <= 0x7B) { // F1..F12
        return (SDL_Scancode)(SDL_SCANCODE_F1 + (vk - 0x70));
    }
    if (vk >= 0x61 && vk <= 0x69) { // NumberPad1..9
        return (SDL_Scancode)(SDL_SCANCODE_KP_1 + (vk - 0x61));
    }

    switch (vk) {
    case 0x08: return SDL_SCANCODE_BACKSPACE;
    case 0x09: return SDL_SCANCODE_TAB;
    case 0x0D: return SDL_SCANCODE_RETURN;
    case 0x10: return SDL_SCANCODE_LSHIFT;
    case 0x11: return SDL_SCANCODE_LCTRL;
    case 0x12: return SDL_SCANCODE_LALT;
    case 0x13: return SDL_SCANCODE_PAUSE;
    case 0x14: return SDL_SCANCODE_CAPSLOCK;
    case 0x1B: return SDL_SCANCODE_ESCAPE;
    case 0x20: return SDL_SCANCODE_SPACE;
    case 0x21: return SDL_SCANCODE_PAGEUP;
    case 0x22: return SDL_SCANCODE_PAGEDOWN;
    case 0x23: return SDL_SCANCODE_END;
    case 0x24: return SDL_SCANCODE_HOME;
    case 0x25: return SDL_SCANCODE_LEFT;
    case 0x26: return SDL_SCANCODE_UP;
    case 0x27: return SDL_SCANCODE_RIGHT;
    case 0x28: return SDL_SCANCODE_DOWN;
    case 0x2C: return SDL_SCANCODE_PRINTSCREEN;
    case 0x2D: return SDL_SCANCODE_INSERT;
    case 0x2E: return SDL_SCANCODE_DELETE;
    case 0x5B: return SDL_SCANCODE_LGUI;
    case 0x5C: return SDL_SCANCODE_RGUI;
    case 0x5D: return SDL_SCANCODE_APPLICATION;
    case 0x60: return SDL_SCANCODE_KP_0;
    case 0x6A: return SDL_SCANCODE_KP_MULTIPLY;
    case 0x6B: return SDL_SCANCODE_KP_PLUS;
    case 0x6D: return SDL_SCANCODE_KP_MINUS;
    case 0x6E: return SDL_SCANCODE_KP_PERIOD;
    case 0x6F: return SDL_SCANCODE_KP_DIVIDE;
    case 0x90: return SDL_SCANCODE_NUMLOCKCLEAR;
    case 0x91: return SDL_SCANCODE_SCROLLLOCK;
    case 0xA0: return SDL_SCANCODE_LSHIFT;
    case 0xA1: return SDL_SCANCODE_RSHIFT;
    case 0xA2: return SDL_SCANCODE_LCTRL;
    case 0xA3: return SDL_SCANCODE_RCTRL;
    case 0xA4: return SDL_SCANCODE_LALT;
    case 0xA5: return SDL_SCANCODE_RALT;
    case 0xA6: return SDL_SCANCODE_AC_BACK; // GoBack
    case 0xA7: return SDL_SCANCODE_AC_FORWARD;
    case 0xBA: return SDL_SCANCODE_SEMICOLON;
    case 0xBB: return SDL_SCANCODE_EQUALS;
    case 0xBC: return SDL_SCANCODE_COMMA;
    case 0xBD: return SDL_SCANCODE_MINUS;
    case 0xBE: return SDL_SCANCODE_PERIOD;
    case 0xBF: return SDL_SCANCODE_SLASH;
    case 0xC0: return SDL_SCANCODE_GRAVE;
    case 0xDB: return SDL_SCANCODE_LEFTBRACKET;
    case 0xDC: return SDL_SCANCODE_BACKSLASH;
    case 0xDD: return SDL_SCANCODE_RIGHTBRACKET;
    case 0xDE: return SDL_SCANCODE_APOSTROPHE;
    default: return SDL_SCANCODE_UNKNOWN;
    }
}

void OnKey(KeyEventArgs const &args, bool down)
{
    SDL_Scancode code = ScancodeFor(args.VirtualKey());
    if (g_edit_focused && (code == SDL_SCANCODE_BACKSPACE || code == SDL_SCANCODE_RETURN)) {
        return;
    }
    if (code != SDL_SCANCODE_UNKNOWN) {
        SDL_SendKeyboardKey(0, SDL_DEFAULT_KEYBOARD_ID, (int)args.VirtualKey(), code, down);
    }
}

void OnCharacter(CharacterReceivedEventArgs const &args)
{
    if (!g_text_input || g_edit_focused) {
        return;
    }
    uint32_t ch = args.KeyCode();
    // Control characters arrive as keys (backspace, return, tab).
    if (ch < 0x20 || ch == 0x7F) {
        return;
    }
    // A surrogate pair arrives in two halves.
    static uint32_t high = 0;
    if (ch >= 0xD800 && ch <= 0xDBFF) {
        high = ch;
        return;
    }
    if (ch >= 0xDC00 && ch <= 0xDFFF) {
        if (!high) {
            return;
        }
        ch = 0x10000 + ((high - 0xD800) << 10) + (ch - 0xDC00);
        high = 0;
    }
    char utf8[5];
    char *end = SDL_UCS4ToUTF8(ch, utf8);
    *end = '\0';
    SDL_SendKeyboardText(utf8);
}

// Pointers. Touch and pen are fingers, and SDL makes the mouse events out
// of the first one (SDL_HINT_TOUCH_MOUSE_EVENTS); a mouse is a mouse.
const SDL_TouchID TOUCH_ID = 1;

// A swipe down from the top of the screen -- a finger put down in the top
// sixth and lifted a quarter of the screen lower, mostly straight down,
// within a second -- is the AC Home key, which Ren'Py takes for "close the
// menu" (renpy/common/00w10m.rpy). It is made here, not as a Ren'Py gesture,
// because games replace Ren'Py's gesture recognizer and ignore swipes in
// menus (Umineko does), which is where this one is wanted. The touches
// themselves go on to the game as they are. (From the very edge, the phone
// opens its action centre instead.)
struct {
    SDL_FingerID finger = 0;
    float x = 0.0f, y = 0.0f;
    Uint64 start = 0;
} g_top_swipe;

void TopSwipe(SDL_EventType kind, SDL_FingerID finger, float x, float y)
{
    switch (kind) {
    case SDL_EVENT_FINGER_DOWN:
        if (y < 1.0f / 6.0f) {
            g_top_swipe.finger = finger;
            g_top_swipe.x = x;
            g_top_swipe.y = y;
            g_top_swipe.start = SDL_GetTicks();
        } else if (finger == g_top_swipe.finger) {
            g_top_swipe.finger = 0;
        }
        break;
    case SDL_EVENT_FINGER_UP:
        if (finger == g_top_swipe.finger) {
            g_top_swipe.finger = 0;
            float dy = y - g_top_swipe.y;
            float dx = SDL_fabsf(x - g_top_swipe.x);
            if (dy >= 0.25f && dy >= 2.0f * dx && SDL_GetTicks() - g_top_swipe.start <= 1000) {
                static int logged = 0;
                if (logged < 20) {
                    logged++;
                    SDL_Log("w10m: swipe down from the top: AC Home");
                }
                SDL_SendKeyboardKey(0, SDL_GLOBAL_KEYBOARD_ID, 0, SDL_SCANCODE_AC_HOME, true);
                SDL_SendKeyboardKey(0, SDL_GLOBAL_KEYBOARD_ID, 0, SDL_SCANCODE_AC_HOME, false);
            }
        }
        break;
    case SDL_EVENT_FINGER_CANCELED:
        if (finger == g_top_swipe.finger) {
            g_top_swipe.finger = 0;
        }
        break;
    default:
        break;
    }
}

void OnPointer(PointerEventArgs const &args, SDL_EventType kind)
{
    if (!g_window) {
        return;
    }

    PointerPoint pt = args.CurrentPoint();
    Point pos = pt.Position();
    Size dips = w10m::WindowSizeDips();
    float scale = PixelsPerDip();

    PointerDeviceType type = PointerDeviceType::Touch;
    try {
        type = pt.PointerDevice().PointerDeviceType();
    } catch (hresult_error const &) {
    }

    if (type == PointerDeviceType::Mouse) {
        SDL_SendMouseMotion(0, g_window, SDL_DEFAULT_MOUSE_ID, false, pos.X * scale, pos.Y * scale);

        if (kind == SDL_EVENT_FINGER_DOWN || kind == SDL_EVENT_FINGER_UP) {
            PointerPointProperties props = pt.Properties();
            static bool left = false, right = false, middle = false;
            bool l = props.IsLeftButtonPressed();
            bool r = props.IsRightButtonPressed();
            bool m = props.IsMiddleButtonPressed();
            if (l != left) {
                SDL_SendMouseButton(0, g_window, SDL_DEFAULT_MOUSE_ID, SDL_BUTTON_LEFT, l);
            }
            if (r != right) {
                SDL_SendMouseButton(0, g_window, SDL_DEFAULT_MOUSE_ID, SDL_BUTTON_RIGHT, r);
            }
            if (m != middle) {
                SDL_SendMouseButton(0, g_window, SDL_DEFAULT_MOUSE_ID, SDL_BUTTON_MIDDLE, m);
            }
            left = l;
            right = r;
            middle = m;
        }
        return;
    }

    // The device's index, or -1: the first device is index 0, which is not a
    // failure. (Taken for one, it dropped every touch.)
    if (SDL_AddTouch(TOUCH_ID, SDL_TOUCH_DEVICE_DIRECT, "touch") < 0) {
        return;
    }

    float x = dips.Width > 0 ? pos.X / dips.Width : 0.0f;
    float y = dips.Height > 0 ? pos.Y / dips.Height : 0.0f;
    x = SDL_clamp(x, 0.0f, 1.0f);
    y = SDL_clamp(y, 0.0f, 1.0f);
    float pressure = 1.0f;
    try {
        pressure = pt.Properties().Pressure();
    } catch (hresult_error const &) {
    }
    SDL_FingerID finger = (SDL_FingerID)pt.PointerId() + 1;

    TopSwipe(kind, finger, x, y);

    switch (kind) {
    case SDL_EVENT_FINGER_DOWN: {
        // Every touch, 300 a run at most: a log then shows where the player
        // tapped, and whether the app still took touches when it seemed hung.
        static int logged = 0;
        if (logged < 300) {
            logged++;
            SDL_Log("w10m: touch down at %.3f, %.3f", x, y);
        }
        SDL_SendTouch(0, TOUCH_ID, finger, g_window, SDL_EVENT_FINGER_DOWN, x, y, pressure);
        break;
    }
    case SDL_EVENT_FINGER_MOTION:
        if (pt.IsInContact()) {
            SDL_SendTouchMotion(0, TOUCH_ID, finger, g_window, x, y, pressure);
        }
        break;
    case SDL_EVENT_FINGER_UP:
        SDL_SendTouch(0, TOUCH_ID, finger, g_window, SDL_EVENT_FINGER_UP, x, y, pressure);
        break;
    case SDL_EVENT_FINGER_CANCELED:
        SDL_SendTouch(0, TOUCH_ID, finger, g_window, SDL_EVENT_FINGER_CANCELED, x, y, pressure);
        break;
    default:
        break;
    }
}

void OnWheel(PointerEventArgs const &args)
{
    if (!g_window) {
        return;
    }
    PointerPointProperties props = args.CurrentPoint().Properties();
    float delta = (float)props.MouseWheelDelta() / 120.0f;
    if (props.IsHorizontalMouseWheel()) {
        SDL_SendMouseWheel(0, g_window, SDL_DEFAULT_MOUSE_ID, delta, 0.0f, SDL_MOUSEWHEEL_NORMAL);
    } else {
        SDL_SendMouseWheel(0, g_window, SDL_DEFAULT_MOUSE_ID, 0.0f, delta, SDL_MOUSEWHEEL_NORMAL);
    }
}

void Connect()
{
    if (g_tokens_window) {
        return;
    }
    CoreWindow window = w10m::Window();
    g_tokens_window = window;

    window.SizeChanged([](CoreWindow const &, WindowSizeChangedEventArgs const &) {
        SendResize();
    });
    window.VisibilityChanged([](CoreWindow const &, VisibilityChangedEventArgs const &args) {
        if (!g_window) {
            return;
        }
        if (args.Visible()) {
            SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_SHOWN, 0, 0);
            SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_RESTORED, 0, 0);
            SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_EXPOSED, 0, 0);
        } else {
            SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_HIDDEN, 0, 0);
            SDL_SendWindowEvent(g_window, SDL_EVENT_WINDOW_MINIMIZED, 0, 0);
        }
    });
    window.Activated([](CoreWindow const &, WindowActivatedEventArgs const &args) {
        if (!g_window) {
            return;
        }
        if (args.WindowActivationState() == CoreWindowActivationState::Deactivated) {
            SDL_SetKeyboardFocus(nullptr);
        } else {
            SDL_SetKeyboardFocus(g_window);
            SDL_SetMouseFocus(g_window);
        }
    });
    window.PointerPressed([](CoreWindow const &, PointerEventArgs const &args) {
        OnPointer(args, SDL_EVENT_FINGER_DOWN);
    });
    window.PointerMoved([](CoreWindow const &, PointerEventArgs const &args) {
        OnPointer(args, SDL_EVENT_FINGER_MOTION);
    });
    window.PointerReleased([](CoreWindow const &, PointerEventArgs const &args) {
        OnPointer(args, SDL_EVENT_FINGER_UP);
    });
    window.PointerCaptureLost([](CoreWindow const &, PointerEventArgs const &args) {
        OnPointer(args, SDL_EVENT_FINGER_CANCELED);
    });
    window.PointerWheelChanged([](CoreWindow const &, PointerEventArgs const &args) {
        OnWheel(args);
    });
    window.KeyDown([](CoreWindow const &, KeyEventArgs const &args) {
        OnKey(args, true);
    });
    window.KeyUp([](CoreWindow const &, KeyEventArgs const &args) {
        OnKey(args, false);
    });
    window.CharacterReceived([](CoreWindow const &, CharacterReceivedEventArgs const &args) {
        OnCharacter(args);
    });

    try {
        DisplayInformation::GetForCurrentView().OrientationChanged([](DisplayInformation const &, IInspectable const &) {
            UpdateDisplayMode();
        });
    } catch (hresult_error const &) {
    }
}

} // namespace

// Video

static bool W10M_VideoInit(SDL_VideoDevice *_this)
{
    if (!w10m::HasWindow()) {
        return SDL_SetError("No CoreWindow: SDL_RunApp must start the application");
    }

    const char *scale = SDL_GetHint(SDL_HINT_W10M_RESOLUTION_SCALE);
    if (scale && *scale) {
        float s = (float)SDL_atof(scale);
        if (s > 0.1f && s <= 1.0f) {
            g_resolution_scale = s;
        }
    }

    SDL_DisplayMode mode;
    SDL_zero(mode);
    mode.format = SDL_PIXELFORMAT_ARGB8888;
    PixelSize(&mode.w, &mode.h);
    mode.refresh_rate = 60.0f;

    SDL_DisplayID id = SDL_AddBasicVideoDisplay(&mode);
    if (!id) {
        return false;
    }
    SDL_VideoDisplay *display = SDL_GetVideoDisplay(id);
    display->natural_orientation = NativeOrientation();
    display->current_orientation = CurrentOrientation();
    display->content_scale = 1.0f;

    Connect();

    // Which way up the screen should be, if the application said so before
    // its window exists (SDL_HINT_ORIENTATIONS): the sooner the turn, the
    // fewer resizes the game sees.
    const char *orientations = SDL_GetHint(SDL_HINT_ORIENTATIONS);
    if (orientations && *orientations) {
        ApplyOrientation(0, 0);
    }

    SDL_Log("w10m: video up, %dx%d pixels (%.2f per DIP)", mode.w, mode.h, PixelsPerDip());
    return true;
}

static void W10M_VideoQuit(SDL_VideoDevice *_this)
{
}

static void W10M_PumpEventsImpl(SDL_VideoDevice *_this)
{
    W10M_PumpEvents();
}

static bool W10M_CreateWindow(SDL_VideoDevice *_this, SDL_Window *window, SDL_PropertiesID create_props)
{
    if (g_window) {
        return SDL_SetError("Windows 10 Mobile has one window");
    }

    ApplyOrientation(window->w, window->h);

    window->x = 0;
    window->y = 0;
    PixelSize(&window->w, &window->h);

    SDL_WindowData *data = (SDL_WindowData *)SDL_calloc(1, sizeof(SDL_WindowData));
    if (!data) {
        return false;
    }
    data->egl_surface = EGL_NO_SURFACE;

    if (window->flags & SDL_WINDOW_OPENGL) {
        if (!_this->egl_data) {
            if (!SDL_GL_LoadLibrary(NULL)) {
                SDL_free(data);
                return false;
            }
        }

        // ANGLE takes the CoreWindow itself, or a property set that names it
        // and the scale the swap chain is drawn at.
        IInspectable native{ nullptr };
        if (g_resolution_scale != 1.0f) {
            winrt::Windows::Foundation::Collections::PropertySet props;
            props.Insert(L"EGLNativeWindowTypeProperty", w10m::Window());
            props.Insert(L"EGLRenderResolutionScaleProperty", PropertyValue::CreateSingle(g_resolution_scale));
            native = props;
        } else {
            native = w10m::Window();
        }

        data->egl_surface = SDL_EGL_CreateSurface(_this, window, (NativeWindowType)winrt::get_abi(native));
        if (data->egl_surface == EGL_NO_SURFACE) {
            SDL_free(data);
            return false;
        }
    }

    // The drawable's size, now that the GL library (and with it the
    // resolution scale) is settled.
    PixelSize(&window->w, &window->h);

    window->internal = data;
    g_window = window;
    W10M_SetSDLWindow(window);

    SetFullscreen(true);
    window->flags |= SDL_WINDOW_FULLSCREEN;

    SDL_SetMouseFocus(window);
    SDL_SetKeyboardFocus(window);

    SDL_Log("w10m: window %dx%d", window->w, window->h);
    return true;
}

static void W10M_DestroyWindow(SDL_VideoDevice *_this, SDL_Window *window)
{
    SDL_WindowData *data = window->internal;
    if (data) {
        if (data->egl_surface != EGL_NO_SURFACE) {
            SDL_EGL_DestroySurface(_this, data->egl_surface);
        }
        SDL_free(data);
        window->internal = NULL;
    }
    if (g_window == window) {
        g_window = nullptr;
        W10M_SetSDLWindow(nullptr);
    }
}

static SDL_FullscreenResult W10M_SetWindowFullscreen(SDL_VideoDevice *_this, SDL_Window *window, SDL_VideoDisplay *display, SDL_FullscreenOp fullscreen)
{
    // The window is the screen and stays full screen. SDL leaves full screen
    // for a window that is minimized, which is what going to the background
    // tells it, from inside the Suspending event: that would bring the
    // status bar back and resize the game on every resume, and asks the
    // shell for it while the app is being suspended.
    if (fullscreen == SDL_FULLSCREEN_OP_LEAVE) {
        return SDL_FULLSCREEN_SUCCEEDED;
    }
    SetFullscreen(true);
    return SDL_FULLSCREEN_SUCCEEDED;
}

static void W10M_GetWindowSizeInPixels(SDL_VideoDevice *_this, SDL_Window *window, int *w, int *h)
{
    PixelSize(w, h);
}

static void W10M_SetWindowSize(SDL_VideoDevice *_this, SDL_Window *window)
{
    // The window is the screen; asking for another size changes only which
    // way up it is.
    ApplyOrientation(window->pending.w, window->pending.h);
    int w, h;
    PixelSize(&w, &h);
    SDL_SendWindowEvent(window, SDL_EVENT_WINDOW_RESIZED, w, h);
}

// OpenGL ES through ANGLE

static bool W10M_GLES_LoadLibrary(SDL_VideoDevice *_this, const char *path)
{
    if (!SDL_EGL_LoadLibraryOnly(_this, path)) {
        return false;
    }

    PFNEGLGETPLATFORMDISPLAYEXTPROC getPlatformDisplay =
        (PFNEGLGETPLATFORMDISPLAYEXTPROC)_this->egl_data->eglGetProcAddress("eglGetPlatformDisplayEXT");
    if (!getPlatformDisplay) {
        return SDL_SetError("ANGLE has no eglGetPlatformDisplayEXT");
    }

    // Feature level 10 and up first; then 9_3, which is all the Lumia
    // 550/650/950 GPUs offer; then WARP, the software rasteriser.
    const EGLint fl10[] = {
        EGL_PLATFORM_ANGLE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_D3D11_ANGLE,
        EGL_PLATFORM_ANGLE_ENABLE_AUTOMATIC_TRIM_ANGLE, EGL_TRUE,
        EGL_NONE
    };
    const EGLint fl93[] = {
        EGL_PLATFORM_ANGLE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_D3D11_ANGLE,
        EGL_PLATFORM_ANGLE_MAX_VERSION_MAJOR_ANGLE, 9,
        EGL_PLATFORM_ANGLE_MAX_VERSION_MINOR_ANGLE, 3,
        EGL_PLATFORM_ANGLE_ENABLE_AUTOMATIC_TRIM_ANGLE, EGL_TRUE,
        EGL_NONE
    };
    const EGLint warp[] = {
        EGL_PLATFORM_ANGLE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_D3D11_ANGLE,
        EGL_PLATFORM_ANGLE_DEVICE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_DEVICE_TYPE_WARP_ANGLE,
        EGL_PLATFORM_ANGLE_ENABLE_AUTOMATIC_TRIM_ANGLE, EGL_TRUE,
        EGL_NONE
    };
    const EGLint *attempts[] = { fl10, fl93, warp };
    const char *names[] = { "Direct3D 11", "Direct3D 11, capped at feature level 9_3", "WARP" };
    int first = 0;
    int last = 2;

    const char *device = SDL_GetHint(SDL_HINT_W10M_ANGLE_DEVICE);
    bool forced = false;
    if (device && SDL_strcasecmp(device, "fl9_3") == 0) {
        first = last = 1;
        forced = true;
    } else if (device && SDL_strcasecmp(device, "warp") == 0) {
        first = last = 2;
        forced = true;
    }

    // ANGLE offers OpenGL ES 3 from feature level 10 up; a GPU that stops at
    // 9_3 -- the Lumias' Adreno 3xx -- gives OpenGL ES 2 only. An application
    // asking for ES 3 (Ren'Py does, first) gets the GPU or nothing, so that it
    // asks again for ES 2 (Ren'Py does, on this platform) and draws on the
    // GPU, rather than getting ES 3 from WARP, which is feature level 11 on
    // the CPU and slower than any phone's GPU. For ES 2, WARP is the last
    // resort.
    bool want_es3 = _this->gl_config.major_version >= 3;
    if (want_es3 && !forced) {
        last = 0;
    }

    EGLDisplay display = EGL_NO_DISPLAY;
    EGLint major = 0, minor = 0;
    int chosen = -1;
    for (int i = first; i <= last; i++) {
        display = getPlatformDisplay(EGL_PLATFORM_ANGLE_ANGLE, EGL_DEFAULT_DISPLAY, attempts[i]);
        if (display == EGL_NO_DISPLAY || _this->egl_data->eglInitialize(display, &major, &minor) != EGL_TRUE) {
            display = EGL_NO_DISPLAY;
            continue;
        }

        if (want_es3) {
            const EGLint es3[] = { EGL_RENDERABLE_TYPE, 0x40 /* EGL_OPENGL_ES3_BIT_KHR */, EGL_NONE };
            EGLConfig config;
            EGLint count = 0;
            _this->egl_data->eglChooseConfig(display, es3, &config, 1, &count);
            if (count < 1) {
                SDL_Log("w10m: %s offers no OpenGL ES 3", names[i]);
                _this->egl_data->eglTerminate(display);
                display = EGL_NO_DISPLAY;
                continue;
            }
        }

        SDL_Log("w10m: EGL %d.%d on %s, for OpenGL ES %d", major, minor, names[i], want_es3 ? 3 : 2);
        chosen = i;
        break;
    }

    if (display == EGL_NO_DISPLAY) {
        return SDL_SetError("ANGLE could not initialize Direct3D 11%s", want_es3 ? " for OpenGL ES 3" : "");
    }

    // WARP draws on the CPU: a quarter of the pixels (half the resolution
    // each way) unless SDL_W10M_RESOLUTION_SCALE says otherwise.
    if (chosen == 2 && !SDL_GetHint(SDL_HINT_W10M_RESOLUTION_SCALE)) {
        g_resolution_scale = 0.5f;
        UpdateDisplayMode();
    }

    _this->egl_data->egl_display = display;
    _this->egl_data->egl_version_major = major;
    _this->egl_data->egl_version_minor = minor;
    _this->egl_data->is_offscreen = false;

    if (path) {
        SDL_strlcpy(_this->gl_config.driver_path, path, sizeof(_this->gl_config.driver_path));
    } else {
        *_this->gl_config.driver_path = '\0';
    }
    return true;
}

static SDL_GLContext W10M_GLES_CreateContext(SDL_VideoDevice *_this, SDL_Window *window)
{
    return SDL_EGL_CreateContext(_this, window->internal->egl_surface);
}

static bool W10M_GLES_MakeCurrent(SDL_VideoDevice *_this, SDL_Window *window, SDL_GLContext context)
{
    if (window && context) {
        return SDL_EGL_MakeCurrent(_this, window->internal->egl_surface, context);
    }
    return SDL_EGL_MakeCurrent(_this, NULL, NULL);
}

static bool W10M_GLES_SwapWindow(SDL_VideoDevice *_this, SDL_Window *window)
{
    return SDL_EGL_SwapBuffers(_this, window->internal->egl_surface);
}

static EGLSurface W10M_GLES_GetEGLSurface(SDL_VideoDevice *_this, SDL_Window *window)
{
    return window->internal->egl_surface;
}

static void W10M_GLES_DefaultProfileConfig(SDL_VideoDevice *_this, int *mask, int *major, int *minor)
{
    *mask = SDL_GL_CONTEXT_PROFILE_ES;
    *major = 2;
    *minor = 0;
}

// Text input. A window made of a CoreWindow alone has nothing focused for
// the on-screen keyboard to type into, so text input is a CoreTextEditContext
// (Windows.UI.Text.Core): while SDL's text input is on it has the focus, the
// keyboard types into it, and what it changes becomes SDL text and
// backspaces.
//
// The context's text is a model, not the game's: SDL does not know what the
// game's input field holds. It is kept at a run of placeholder spaces before
// the caret, so that the keyboard always has something to delete -- a
// backspace on an empty context would be swallowed -- and every deletion is
// a backspace for the game.

namespace {

using namespace winrt::Windows::UI::Text::Core;

const int PLACEHOLDER = 32;
CoreTextEditContext g_edit{ nullptr };
std::wstring g_model;

void ResetModel()
{
    g_model.assign(PLACEHOLDER, L' ');
    if (g_edit) {
        CoreTextRange all{ 0, (int32_t)g_model.size() };
        CoreTextRange caret{ (int32_t)g_model.size(), (int32_t)g_model.size() };
        g_edit.NotifyTextChanged(all, (int32_t)g_model.size(), caret);
    }
}

void SendKeyPress(SDL_Scancode code)
{
    SDL_SendKeyboardKey(0, SDL_DEFAULT_KEYBOARD_ID, 0, code, true);
    SDL_SendKeyboardKey(0, SDL_DEFAULT_KEYBOARD_ID, 0, code, false);
}

void OnTextUpdating(CoreTextTextUpdatingEventArgs const &args)
{
    CoreTextRange range = args.Range();
    std::wstring text(args.Text());

    int32_t start = SDL_clamp(range.StartCaretPosition, 0, (int32_t)g_model.size());
    int32_t end = SDL_clamp(range.EndCaretPosition, start, (int32_t)g_model.size());

    // What is replaced is deleted from the game's field first: one
    // backspace for each character, as far as the deletion reaches back
    // from the caret (the end of the model).
    for (int32_t i = start; i < end; i++) {
        SendKeyPress(SDL_SCANCODE_BACKSPACE);
    }

    std::wstring typed;
    for (wchar_t c : text) {
        if (c == L'\r' || c == L'\n') {
            if (!typed.empty()) {
                char *utf8 = WIN_StringToUTF8W(typed.c_str());
                SDL_SendKeyboardText(utf8);
                SDL_free(utf8);
                typed.clear();
            }
            SendKeyPress(SDL_SCANCODE_RETURN);
        } else {
            typed += c;
        }
    }
    if (!typed.empty()) {
        char *utf8 = WIN_StringToUTF8W(typed.c_str());
        SDL_SendKeyboardText(utf8);
        SDL_free(utf8);
    }

    g_model.replace(start, end - start, text);
    args.Result(CoreTextTextUpdatingResult::Succeeded);

    // Refilled once the run of placeholders runs low, so the next backspace
    // still has something to delete.
    if (g_model.size() < PLACEHOLDER / 2 || g_model.size() > 4 * PLACEHOLDER) {
        ResetModel();
    }
}

void EnsureEditContext()
{
    if (g_edit) {
        return;
    }

    g_edit = CoreTextServicesManager::GetForCurrentView().CreateEditContext();
    g_edit.InputScope(CoreTextInputScope::Default);
    g_edit.InputPaneDisplayPolicy(CoreTextInputPaneDisplayPolicy::Manual);

    g_edit.TextRequested([](CoreTextEditContext const &, CoreTextTextRequestedEventArgs const &args) {
        CoreTextTextRequest request = args.Request();
        CoreTextRange range = request.Range();
        int32_t start = SDL_clamp(range.StartCaretPosition, 0, (int32_t)g_model.size());
        int32_t end = SDL_clamp(range.EndCaretPosition, start, (int32_t)g_model.size());
        request.Text(winrt::hstring(g_model.substr(start, end - start)));
    });
    g_edit.SelectionRequested([](CoreTextEditContext const &, CoreTextSelectionRequestedEventArgs const &args) {
        int32_t caret = (int32_t)g_model.size();
        args.Request().Selection(CoreTextRange{ caret, caret });
    });
    g_edit.SelectionUpdating([](CoreTextEditContext const &, CoreTextSelectionUpdatingEventArgs const &args) {
        // The caret stays at the end: the game's field moves its own.
        args.Result(CoreTextSelectionUpdatingResult::Failed);
    });
    g_edit.TextUpdating([](CoreTextEditContext const &, CoreTextTextUpdatingEventArgs const &args) {
        OnTextUpdating(args);
    });
    g_edit.FocusRemoved([](CoreTextEditContext const &, IInspectable const &) {
        g_edit_focused = false;
    });

    ResetModel();
}

} // namespace

static bool W10M_StartTextInput(SDL_VideoDevice *_this, SDL_Window *window, SDL_PropertiesID props)
{
    g_text_input = true;
    try {
        EnsureEditContext();
        ResetModel();
        if (!g_edit_focused) {
            g_edit.NotifyFocusEnter();
            g_edit_focused = true;
        }
    } catch (hresult_error const &e) {
        SDL_Log("w10m: no text input context: 0x%08x", (unsigned)e.code());
    }
    return true;
}

static bool W10M_StopTextInput(SDL_VideoDevice *_this, SDL_Window *window)
{
    g_text_input = false;
    try {
        if (g_edit && g_edit_focused) {
            g_edit.NotifyFocusLeave();
            g_edit_focused = false;
        }
    } catch (hresult_error const &) {
    }
    return true;
}

static bool W10M_HasScreenKeyboardSupport(SDL_VideoDevice *_this)
{
    return true;
}

static void W10M_ShowScreenKeyboard(SDL_VideoDevice *_this, SDL_Window *window, SDL_PropertiesID props)
{
    try {
        InputPane::GetForCurrentView().TryShow();
    } catch (hresult_error const &e) {
        SDL_Log("w10m: the keyboard would not show: 0x%08x", (unsigned)e.code());
    }
}

static void W10M_HideScreenKeyboard(SDL_VideoDevice *_this, SDL_Window *window)
{
    try {
        InputPane::GetForCurrentView().TryHide();
    } catch (hresult_error const &) {
    }
}

static void W10M_DeleteDevice(SDL_VideoDevice *device)
{
    SDL_free(device->internal);
    SDL_free(device);
}

static SDL_VideoDevice *W10M_CreateDevice(void)
{
    if (!w10m::HasWindow()) {
        return NULL;
    }

    SDL_VideoDevice *device = (SDL_VideoDevice *)SDL_calloc(1, sizeof(SDL_VideoDevice));
    if (!device) {
        return NULL;
    }
    SDL_VideoData *data = (SDL_VideoData *)SDL_calloc(1, sizeof(SDL_VideoData));
    if (!data) {
        SDL_free(device);
        return NULL;
    }
    device->internal = data;

    device->VideoInit = W10M_VideoInit;
    device->VideoQuit = W10M_VideoQuit;
    device->PumpEvents = W10M_PumpEventsImpl;

    device->CreateSDLWindow = W10M_CreateWindow;
    device->DestroyWindow = W10M_DestroyWindow;
    device->SetWindowFullscreen = W10M_SetWindowFullscreen;
    device->GetWindowSizeInPixels = W10M_GetWindowSizeInPixels;
    device->SetWindowSize = W10M_SetWindowSize;

    device->GL_LoadLibrary = W10M_GLES_LoadLibrary;
    device->GL_GetProcAddress = SDL_EGL_GetProcAddressInternal;
    device->GL_UnloadLibrary = SDL_EGL_UnloadLibrary;
    device->GL_CreateContext = W10M_GLES_CreateContext;
    device->GL_MakeCurrent = W10M_GLES_MakeCurrent;
    device->GL_SetSwapInterval = SDL_EGL_SetSwapInterval;
    device->GL_GetSwapInterval = SDL_EGL_GetSwapInterval;
    device->GL_SwapWindow = W10M_GLES_SwapWindow;
    device->GL_DestroyContext = SDL_EGL_DestroyContext;
    device->GL_GetEGLSurface = W10M_GLES_GetEGLSurface;
    device->GL_DefaultProfileConfig = W10M_GLES_DefaultProfileConfig;

    device->StartTextInput = W10M_StartTextInput;
    device->StopTextInput = W10M_StopTextInput;
    device->HasScreenKeyboardSupport = W10M_HasScreenKeyboardSupport;
    device->ShowScreenKeyboard = W10M_ShowScreenKeyboard;
    device->HideScreenKeyboard = W10M_HideScreenKeyboard;

    device->free = W10M_DeleteDevice;

    device->device_caps = VIDEO_DEVICE_CAPS_SENDS_FULLSCREEN_DIMENSIONS | VIDEO_DEVICE_CAPS_FULLSCREEN_ONLY;

    return device;
}

static bool W10M_ShowMessageBox(const SDL_MessageBoxData *messageboxdata, int *buttonID)
{
    // A MessageDialog is asynchronous, and the view's thread -- where this
    // is called from -- cannot wait for it without stopping the very
    // dispatcher it needs. The message goes to the log instead.
    SDL_Log("w10m: message box: %s: %s", messageboxdata->title ? messageboxdata->title : "",
            messageboxdata->message ? messageboxdata->message : "");
    if (buttonID) {
        *buttonID = messageboxdata->numbuttons > 0 ? messageboxdata->buttons[0].buttonID : -1;
    }
    return true;
}

// Testing from the PC, which can't touch the screen: a touch as the screen
// would send it, through SDL's touch events (and the mouse events SDL makes
// of them). phase is 0 down, 1 move, 2 up; x and y are 0..1 of the window.
// Call it on the main thread, between two pumps of events.
extern "C" void SDL_W10M_InjectTouch(int phase, float x, float y)
{
    if (!g_window || SDL_AddTouch(TOUCH_ID, SDL_TOUCH_DEVICE_DIRECT, "touch") < 0) {
        return;
    }

    // Far from the PointerIds of real fingers.
    const SDL_FingerID finger = 0x7000;
    x = SDL_clamp(x, 0.0f, 1.0f);
    y = SDL_clamp(y, 0.0f, 1.0f);

    switch (phase) {
    case 0:
        SDL_SendTouch(0, TOUCH_ID, finger, g_window, SDL_EVENT_FINGER_DOWN, x, y, 1.0f);
        break;
    case 1:
        SDL_SendTouchMotion(0, TOUCH_ID, finger, g_window, x, y, 1.0f);
        break;
    default:
        SDL_SendTouch(0, TOUCH_ID, finger, g_window, SDL_EVENT_FINGER_UP, x, y, 1.0f);
        break;
    }
}

extern "C" VideoBootStrap W10M_bootstrap = {
    W10M_DRIVER_NAME, "SDL Windows 10 Mobile video driver",
    W10M_CreateDevice,
    W10M_ShowMessageBox,
    false
};

#endif // SDL_VIDEO_DRIVER_W10M
