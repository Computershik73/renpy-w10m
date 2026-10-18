/*
  Simple DirectMedia Layer, Windows 10 Mobile (renpy-w10m).

  The user's languages, from the globalization preferences.
*/

#include "SDL_internal.h"

#ifdef SDL_PLATFORM_W10M

#include <unknwn.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.System.UserProfile.h>

#include <string>

extern "C" {
#include "../SDL_syslocale.h"
#include "../../core/windows/SDL_windows.h"
}

extern "C" bool SDL_SYS_GetPreferredLocales(char *buf, size_t buflen)
{
    std::string out;
    try {
        for (auto const &lang : winrt::Windows::System::UserProfile::GlobalizationPreferences::Languages()) {
            char *utf8 = WIN_StringToUTF8W(lang.c_str());
            if (!utf8) {
                continue;
            }
            // "ru-RU" -> "ru_RU", as SDL_GetPreferredLocales wants it.
            for (char *p = utf8; *p; p++) {
                if (*p == '-') {
                    *p = '_';
                }
            }
            if (!out.empty()) {
                out += ',';
            }
            out += utf8;
            SDL_free(utf8);
        }
    } catch (winrt::hresult_error const &) {
        return false;
    }

    SDL_strlcpy(buf, out.c_str(), buflen);
    return true;
}

#endif // SDL_PLATFORM_W10M
