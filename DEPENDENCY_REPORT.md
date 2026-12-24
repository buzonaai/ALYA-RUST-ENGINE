# Alya - dependency and Python-version report

## Why the install failed (root causes)

1. **Wrong Python.** setup.bat used whichever `python` came first on PATH. On your PC that is Python 3.14.7.
   Alya's audio and game packages have no ready-made Windows files for Python 3.14, so pip tried to compile them.
2. **Wrong pygame.** Classic `pygame` has no Python 3.14 file, so pip tried to build it from source and failed
   with `setuptools._distutils.msvccompiler` (your first error).
3. **PyAudio has no Python 3.14 file either.** Its newest Windows files are for Python 3.12 and 3.13, so pip tried
   to compile it, which needs Microsoft Visual C++ 14.0 (your second error). Installing the compiler would have
   been a workaround, not a fix: the next package would have failed the same way.
4. **The installer proved nothing.** It hid pip's output, did not check the Python version, and never imported
   the packages, so a "successful" pip run could still leave Alya unable to start.
5. **Undeclared packages.** Five optional integrations (Spotify, YouTube, brightness, precise volume, local AI)
   were never in the requirements, so those features silently stayed off.

## Decision

Python **3.12, 64-bit** is the supported runtime. Every compiled package is installed from a ready-made file.
Nothing needs a C compiler on your PC.

## Dependency-by-dependency

Evidence came from the PyPI file listings found with web search during this repair. Packages marked
"not checked" were not individually verified; the installer's real import check covers them on your PC.

| Package | Needed for | Python 3.14 Windows file | Python 3.12 Windows file | Decision |
|---|---|---|---|---|
| PyAudio 0.2.14 | microphone (voice input) | **No** (PyPI lists cp312 and cp313 win_amd64 only) | **Yes**, `PyAudio-0.2.14-cp312-cp312-win_amd64.whl` | Pinned `PyAudio==0.2.14`; installed with `--only-binary` |
| pygame 2.6.1 (classic) | voice playback | Not listed (your error shows it built from source) | cp313 seen; cp312 not checked | **Replaced** by pygame-ce |
| pygame-ce 2.5.8 | voice playback (same `import pygame`) | **Yes**, cp314 win_amd64 | **Yes**, cp312 win_amd64 | Pinned `pygame-ce==2.5.8`; installed with `--only-binary` |
| ctranslate2 (under faster-whisper) | local speech recognition | not checked | **Yes** for cp312 win_amd64 (versions 3.24.0 and 4.1.0 seen) | Use Python 3.12; faster-whisper>=1.0 |
| numpy, psutil, Pillow | system and image support | not checked | expected to have Windows files; not individually verified | `--only-binary` in setup.bat; the import check confirms |
| customtkinter, SpeechRecognition, pyttsx3, mss, pyautogui, groq, edge-tts, google-*, send2trash | core features | pure Python or no compiled part | pure Python or no compiled part | `--prefer-binary`; import check confirms |
| pywin32 (pulled in by pyttsx3) | offline voice | not checked | expected; not individually verified | Installed automatically; import check confirms |
| winrt-* (Windows notifications) | WhatsApp alerts | not checked | not checked | Optional; a failure stays off and is reported |
| ollama, spotipy, yt-dlp, pycaw, screen-brightness-control | optional features | pure Python | pure Python | Optional file; a failure is reported and the feature stays off |
| pygetwindow | Linux fallback only | n/a | n/a | Not a Windows requirement (Windows uses the Win32 API) |

## What the installer now guarantees (and what it cannot)

Guaranteed by the scripts: Python 3.12 64-bit is required and found through the launcher; the venv is rebuilt if it
was made with another Python; compiled packages must come as ready-made files or setup stops; pip output is shown;
every required package is imported after installation; a failure names the package, the error, and the fix.

Cannot be guaranteed by the scripts alone: that a future release of a package drops its Windows file for 3.12.
The verification step would then name the package on your PC rather than letting the app fail later.
