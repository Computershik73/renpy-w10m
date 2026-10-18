/*
  SDL build configuration for Windows 10 Mobile (ARM32, UWP app container).

  SDL 3 has no UWP platform any more ("Windows RT/UWP is no longer
  supported"), so this build is a Win32 one -- compiled against the desktop
  headers -- whose window, input, main loop, paths and locale come from the
  w10m sources of renpy-w10m (src/core/w10m, src/video/w10m and friends)
  instead of USER32 and the shell, neither of which a phone has.

  What the phone's OS really exports is decided at link time, against the
  OneCore umbrella libraries of the oldest SDK the package supports.
*/

#ifndef SDL_build_config_w10m_h_
#define SDL_build_config_w10m_h_
#define SDL_build_config_h_

#include <SDL3/SDL_platform_defines.h>

#define SDL_PLATFORM_W10M 1

#include <winsdkver.h>
#include <sdkddkver.h>

#define HAVE_STDINT_H 1
#define HAVE_STDARG_H 1
#define HAVE_STDDEF_H 1

#define HAVE_MMDEVICEAPI_H 1
#define HAVE_AUDIOCLIENT_H 1
#define HAVE_ROAPI_H 1
#define HAVE_D3D11_H 1
#define HAVE_DXGI_H 1

#define HAVE_LIBC 1
#define HAVE_FLOAT_H 1
#define HAVE_LIMITS_H 1
#define HAVE_MATH_H 1
#define HAVE_SIGNAL_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_WCHAR_H 1
#define HAVE_MALLOC 1
#define HAVE_ABS 1
#define HAVE_MEMSET 1
#define HAVE_MEMCPY 1
#define HAVE_MEMMOVE 1
#define HAVE_MEMCMP 1
#define HAVE_STRLEN 1
#define HAVE__STRREV 1
#define HAVE_STRCHR 1
#define HAVE_STRRCHR 1
#define HAVE_STRSTR 1
#define HAVE_STRTOL 1
#define HAVE_STRTOUL 1
#define HAVE_STRTOD 1
#define HAVE_ATOI 1
#define HAVE_ATOF 1
#define HAVE_STRCMP 1
#define HAVE_STRNCMP 1
#define HAVE_STRPBRK 1
#define HAVE_VSNPRINTF 1
#define HAVE_ACOS 1
#define HAVE_ASIN 1
#define HAVE_ATAN 1
#define HAVE_ATAN2 1
#define HAVE_CEIL 1
#define HAVE_COS 1
#define HAVE_EXP 1
#define HAVE_FABS 1
#define HAVE_FLOOR 1
#define HAVE_FMOD 1
#define HAVE_ISINF 1
#define HAVE_ISINF_FLOAT_MACRO 1
#define HAVE_ISNAN 1
#define HAVE_ISNAN_FLOAT_MACRO 1
#define HAVE_LOG 1
#define HAVE_LOG10 1
#define HAVE_POW 1
#define HAVE_SIN 1
#define HAVE_SQRT 1
#define HAVE_TAN 1
#define HAVE_ACOSF 1
#define HAVE_ASINF 1
#define HAVE_ATANF 1
#define HAVE_ATAN2F 1
#define HAVE_CEILF 1
#define HAVE__COPYSIGN 1
#define HAVE_COSF 1
#define HAVE_EXPF 1
#define HAVE_FABSF 1
#define HAVE_FLOORF 1
#define HAVE_FMODF 1
#define HAVE_LOGF 1
#define HAVE_LOG10F 1
#define HAVE_POWF 1
#define HAVE_SINF 1
#define HAVE_SQRTF 1
#define HAVE_TANF 1
#define HAVE_STRTOLL 1
#define HAVE_STRTOULL 1
#define HAVE_VSSCANF 1
#define HAVE_LROUND 1
#define HAVE_LROUNDF 1
#define HAVE_ROUND 1
#define HAVE_ROUNDF 1
#define HAVE_SCALBN 1
#define HAVE_SCALBNF 1
#define HAVE_TRUNC 1
#define HAVE_TRUNCF 1
#define HAVE__FSEEKI64 1

/* Audio: WASAPI through MMDeviceEnumerator, which an app on the phone may
   use (gecko-w10m's cubeb does the same). */
#define SDL_AUDIO_DRIVER_WASAPI 1
#define SDL_AUDIO_DRIVER_DISK 1
#define SDL_AUDIO_DRIVER_DUMMY 1

/* No HID, DirectInput or XInput on a phone. */
#define SDL_JOYSTICK_VIRTUAL 1
#define SDL_JOYSTICK_DUMMY 1
#define SDL_HAPTIC_DUMMY 1
#define SDL_HIDAPI_DISABLED 1
#define SDL_SENSOR_DUMMY 1

/* An app cannot start a process. */
#define SDL_PROCESS_DUMMY 1

#define SDL_LOADSO_WINDOWS 1

#define SDL_THREAD_GENERIC_COND_SUFFIX 1
#define SDL_THREAD_GENERIC_RWLOCK_SUFFIX 1
#define SDL_THREAD_WINDOWS 1

#define SDL_TIME_WINDOWS 1
#define SDL_TIMER_WINDOWS 1

/* The CoreWindow driver, and OpenGL ES 2/3 through ANGLE for the Windows
   Store, linked directly: the package carries libEGL.dll and libGLESv2.dll
   beside the executable. */
#define SDL_VIDEO_DRIVER_W10M 1
#define SDL_VIDEO_DRIVER_DUMMY 1
#define SDL_VIDEO_OPENGL_ES2 1
#define SDL_VIDEO_OPENGL_EGL 1
#define SDL_VIDEO_STATIC_ANGLE 1
#define SDL_VIDEO_RENDER_OGL_ES2 1

#define SDL_POWER_DISABLED 1

#define SDL_FILESYSTEM_W10M 1
#define SDL_FSOPS_WINDOWS 1

#define SDL_CAMERA_DRIVER_DUMMY 1
#define SDL_DIALOG_DUMMY 1
#define SDL_TRAY_DUMMY 1

#endif /* SDL_build_config_w10m_h_ */
