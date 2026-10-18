/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  SDL_OpenURL: the phone's default handler for the URI, through Launcher.
*/

#include "SDL_internal.h"

#ifdef SDL_PLATFORM_W10M

#include <unknwn.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.System.h>

extern "C" {
#include "../SDL_sysurl.h"
#include "../../core/windows/SDL_windows.h"
}

extern "C" bool SDL_SYS_OpenURL(const char *url)
{
    wchar_t *w = WIN_UTF8ToStringW(url);
    if (!w) {
        return false;
    }

    try {
        winrt::Windows::Foundation::Uri uri{ w };
        SDL_free(w);
        // Not waited for: the launch completes on the view's thread, which is
        // the one asking.
        winrt::Windows::System::Launcher::LaunchUriAsync(uri);
        return true;
    } catch (winrt::hresult_error const &e) {
        SDL_free(w);
        return WIN_SetErrorFromHRESULT("Launcher::LaunchUriAsync", e.code());
    }
}

#endif // SDL_PLATFORM_W10M
