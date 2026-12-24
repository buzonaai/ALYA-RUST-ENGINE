# Troubleshooting

First: open the log at %APPDATA%\Alya\alya.log. It shows which tool ran and what went wrong, with secrets removed.

| Symptom | Likely cause | What to do |
|---|---|---|
| Window does not appear | Python or a package missing | Run setup.bat again and read its messages. |
| "Online AI is unavailable" | No Groq key, or no internet | Check the key (setup.bat), check Wi-Fi, then ask "are you online?". |
| "My offline model isn't installed" | Ollama model not pulled | Install the model with Ollama, or use Groq. |
| "I don't know an app called X" | App name not recognised | Say the name as it appears in the Start menu, or open it by its full name. |
| Deleted file still in the folder | Recycle Bin library missing | Run `pip install send2trash` in the Alya folder's .venv and try again. |
| "Permanent deletion is only allowed inside..." | Path outside personal folders | Move the file into Documents, Desktop, Downloads, Pictures, Music or Videos first. |
| Alya stops talking mid-answer | Barge-in triggered (often by speaker sound) | Use headphones. Check `[barge]` lines in the log for levels. |
| Memory does not return a fact | Fact worded differently, or not saved | Ask "what do you remember?" to list stored facts. The fact must share words with the question. |
| Gmail says the setup file is missing | Wrong name or folder | Save as gmail_client_secret.json in %APPDATA%\Alya. |
| Monitor is silent | Battery reading missing (desktop), or cooldown active | Check `alya_memory.py prefs`. Desktops without a battery never report battery alerts. |
| Urdu commands ignored by voice | Speech recognition is English-only | Typed Urdu works in the window; spoken Urdu needs the recogniser change (see the plan). |

## Installation (setup.bat)

| Message | Cause | Fix |
|---|---|---|
| "Microsoft Visual C++ 14.0 or greater is required" | Python 3.14 (or another version) is being used. PyAudio and pygame must be compiled, which needs Visual C++. | Install Python 3.12 64-bit (INSTALL.md, step 1). Run setup.bat again: it rebuilds .venv with 3.12. |
| "setuptools._distutils.msvccompiler" / "Failed to build 'pygame'" | Classic pygame was being built for a new Python. | Current Alya uses pygame-ce 2.5.8. Run setup.bat again. |
| "Python 3.12 (64-bit) was not found" | Python 3.12 64-bit is not installed, or the launcher cannot see it. | Install from python.org with "Add python.exe to PATH" and the py launcher ticked. Run `py -0p` in a terminal to see what is installed. |
| "SETUP STOPPED ... Step that failed" | A required package did not install. The line starting with ERROR names it. | Read that line. Run setup.bat again. If it keeps failing, copy the ERROR line into an email to the developer. |
| "CHECK FAILED. These are required and did not load" | The package installed but cannot be imported. | Run setup.bat again. The table shows the exact error for each package. |
| "Optional features that are not available yet" | Optional packages did not install. | Alya still runs. Run setup.bat again to retry. |
| "This is Python 3.14" when starting Alya | run_alya.bat or alya.py was started with a different Python. | Start Alya with run_alya.bat, not with another Python. |

To see the package check at any time, open a terminal in the Alya folder and run:
`.venv\Scripts\python.exe verify_install.py`
