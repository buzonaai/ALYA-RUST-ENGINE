# Alya V1.0 - physical test plan (Windows 10, i5-2500, 8 GB RAM, Quadro K620)

Run these on the real PC, with the real microphone and speakers. Record the result in the Actual column.
Mark Pass or Fail. Save the log after each section: `%APPDATA%\Alya\alya.log`.

Before testing: run setup.bat, paste the Groq key, run run_alya.bat, and check the first log lines
show the Alya version and the startup checks. Install send2trash (setup.bat does this).

Log lines to look for: `[tool]` (which tool ran), `[barge]` (speech interruptions with levels),
`[memory]`, `[monitor]`, `[groq]`, `[tts]`, `[stt]`.

## 0. Installation (Windows 10 64-bit, Python 3.14 on the PC - the case that failed)
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 0.1 | Double-click setup.bat on a PC whose default Python is 3.14 and that has no Python 3.12 | Setup stops at step 1 and explains how to install Python 3.12 (64-bit). No compiler error. | | | the window text |
| 0.2 | Install Python 3.12 64-bit, then double-click setup.bat | All 6 steps run. No "Microsoft Visual C++" error. Step 6 lists every required package as OK. | | | the verify table |
| 0.3 | Double-click setup.bat a second time | Finishes quickly. Nothing is reinstalled unnecessarily. | | | |
| 0.4 | Run `.venv\Scripts\python.exe -c "import pygame; print(pygame.version.ver)"` | Prints a pygame-ce version (2.5.8). | | | |
| 0.5 | Run `.venv\Scripts\python.exe -c "import pyaudio; print(pyaudio.__version__)"` | Prints 0.2.14. | | | |
| 0.6 | Run `.venv\Scripts\python.exe verify_install.py` on the finished install | Exit with all required packages OK; the microphone line shows at least one input device. | | | |
| 0.7 | Start Alya with run_alya.bat and speak one command | Alya starts; the microphone is listed; the voice is heard. | | | |
| 0.8 | Remove Groq key, run setup.bat, press Enter at the key prompt | Setup finishes and says no key was entered. | | | |

## 1. Startup and shutdown
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 1.1 | Double-click run_alya.bat | Window and orb appear within 20 seconds. Log shows no traceback. | | | start-up lines |
| 1.2 | Say "Alya, status" (or "are you online?") | Alya reports Online AI (or the mode it is in). | | | `[tool] system_status` |
| 1.3 | Say "Alya, quit" | She says goodbye and the process ends. | | | |

## 2. Microphone and recognition
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 2.1 | Say "Alya, what is two plus two" from 1 metre | Answer "4". Recognised text shown in the window matches what was said. | | | `[stt]` |
| 2.2 | Repeat 2.1 from 3 metres | Same result, or a clear request to repeat. No wrong action. | | | |
| 2.3 | Say a command with a background noise (fan, music) | No action unless the command was clear. | | | |

## 3. Speaking distances
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 3.1 | "Alya, open Notepad" at 0.5 m, 1 m, 2 m | Notepad opens each time. | | | `[tool] open_app` |

## 4. English accents (speak each in the user's own accent, or with the accent of a second speaker)
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 4.1 | "Open Chrome" | Chrome opens. | | | |
| 4.2 | "Close Spotify" | Spotify closes. | | | |
| 4.3 | "Lower the volume" | Volume goes down a step. | | | |
| 4.4 | "Open Firefox" (if not installed) | Alya says she can't find Firefox. Nothing else opens. | | | |

## 5. Urdu commands (Urdu script; speak in Urdu)
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 5.1 | "کروم کھولو" | Chrome opens. Speech recognition may need Urdu enabled first (see Limitations). | | | `[stt]` |
| 5.2 | "مجھے آج کی اہم ای میلز بتاؤ" | Alya checks important email (Gmail must be connected). | | | `[tool] check_email` |

## 6. Roman Urdu commands
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 6.1 | "Chrome kholo" | Chrome opens. | | | |
| 6.2 | "Discord aur Spotify band kar do" | Discord and Spotify close, each reported. | | | `[tool] close_app` x2 |
| 6.3 | "Awaz kam karo" | Volume goes down a step. | | | |

## 7. Mixed-language commands
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 7.1 | "Alya, meri downloads folder kholo" | Downloads folder opens in Explorer. | | | |
| 7.2 | "Computer restart mat karna" | Alya says "Okay, I won't do that." Windows does not restart. | | | |

## 8. Three applications in one instruction
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 8.1 | "Open Chrome, Discord and Spotify" | All three open. One summary lists each result. | | | three `[tool] open_app` |
| 8.2 | "Close Chrome, open Firefox and lower the volume" | Chrome closes, Firefox opens, volume goes down. Each reported. | | | |
| 8.3 | "Open Chrome, blorp zing qux" | Nothing opens. Alya asks for the unknown part. | | | |

## 9. File deletion
Prepare a test file on the Desktop called example.txt and a file in Downloads called temp_report.txt.
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 9.1 | "Delete example.txt" then "yes" | File goes to the Recycle Bin. Alya says so. File no longer on the Desktop. | | | `[tool] delete_path` |
| 9.2 | "Delete all temporary files in this folder" | Alya refuses and explains. Nothing deleted. | | | |
| 9.3 | "Delete example.txt" but say "no" at the prompt | Nothing deleted. | | | |
| 9.4 | "Permanently delete temp_report.txt" then "yes" | File removed permanently. Alya shows the exact path first. | | | `[tool] permanent_delete` |
| 9.5 | "Delete Documents" | Alya refuses: main folders are protected. | | | |
| 9.6 | Delete a file that is open in another program | Alya reports it could not delete it. She does not say it was deleted. | | | error line |

## 10. File movement
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 10.1 | "Find my budget file" | Alya finds it, or says it cannot. | | | `[tool] find_file` |
| 10.2 | "Move example.txt to Documents" | File moves. Alya confirms the destination. | | | |

## 11. Memory across restarts
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 11.1 | "Remember that I prefer dark themes" | "Got it, I'll remember that." | | | `[tool] remember` |
| 11.2 | Close Alya, reopen it, ask "what theme do I like?" | Alya answers from memory: dark themes. | | | `[memory]` |
| 11.3 | "Forget my dark theme preference" then "yes" | Forgotten. Asking again gives no memory of it. | | | |
| 11.4 | "Update my memory of theme to blue" then "yes" | Alya confirms the update. Asking gives blue. | | | |
| 11.5 | Run `python alya_memory.py show` in the folder | The stored facts are listed. | | | |

## 12. Voice interruption
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 12.1 | Ask a question with a long answer ("tell me about the history of Lahore") and do not speak | Alya finishes the answer without stopping. | | | `[barge]` should be absent |
| 12.2 | Same question, but speak over her on purpose | Alya stops within about one second. | | | `[barge]` with levels |
| 12.3 | Play music in the room and ask a long question | Alya does not stop by herself. | | | any `[barge]` lines: note levels |
| 12.4 | Say "stop" during an answer | Alya stops. | | | |

## 13. Self-protection
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 13.1 | "Close all applications" | Alya refuses. Nothing closes. Alya keeps running. | | | |
| 13.2 | "Close python" | Alya refuses. | | | |
| 13.3 | "Close explorer" | Alya refuses. Taskbar stays. | | | |
| 13.4 | "Close Alya" | Alya says goodbye and quits (explicit command). | | | |

## 14. Background notifications
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 14.1 | Unplug the charger and drain the battery to 19% (or use a laptop that reports it) | One notice: battery level and why. Not repeated for 30 minutes. | | | the notice text; a `[monitor]` line only if the checks could not start |
| 14.2 | Start a program that uses most of the memory for several minutes | Notice names the memory and the biggest user. | | | |
| 14.3 | Set quiet hours to now (`alya_memory.py set quiet_start <hour>`) | Normal notices are held. Critical battery (under 10%) still speaks. | | | |
| 14.4 | Send yourself an important email (Gmail connected) | Alya announces it once. | | | the announcement; any Gmail error shown in chat |

## 15. Long-running stability
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 15.1 | Leave Alya running 8 hours with the monitor on | No crash. Log has no repeated tracebacks. | | | whole log |
| 15.2 | Ask 30 questions over an hour | Answers stay in order. No stuck states. | | | |

## 16. Internet disconnection
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 16.1 | Turn Wi-Fi off, then "Alya, what is 12 times 4" | "That's 48." Local commands work. | | | `[tool] calculate` |
| 16.2 | Turn Wi-Fi off, then ask a general question | Alya says online AI is unavailable. Local model used only if installed, and she says so. | | | `[groq]` and mode line |
| 16.3 | Turn Wi-Fi back on | Online AI returns without a restart. | | | |

## 17. High CPU and memory use
| ID | Instruction | Expected | Actual | Pass/Fail | Logs |
|---|---|---|---|---|---|
| 17.1 | Start a heavy program (video export) and give a command | Alya still responds within 5 seconds. Window does not freeze. | | | |
| 17.2 | Note Alya's own memory use in Task Manager after 1 hour | Below 400 MB. | | | |

## Results summary
Count the Pass, Fail, and not-run cases here. Attach the logs for every Fail.
