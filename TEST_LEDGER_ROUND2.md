# Test ledger — Round 2 (after your Windows 10 testing)

Nothing below has been run on Windows by me. "Needs your test" means: run it on your PC and tell me the result.
Mocked and static tests are NOT Windows verification.

## Previously passing on your PC — must not regress
Re-test all of these on your PC after installing this build.
| ID | Test | Status now |
|---|---|---|
| T01 | Open Notepad | Regression guard (static) — NEEDS YOUR TEST |
| T02 | Open browser | Regression guard (static) — NEEDS YOUR TEST |
| T03 | Open folder | Regression guard (static) — NEEDS YOUR TEST |
| T05 | Switch applications (Alt+Tab) | Regression guard (static) — NEEDS YOUR TEST |
| T06 | Minimize all windows (Win+D) | Regression guard (static) — NEEDS YOUR TEST |
| T07 | Restore all windows | Regression guard (static) — NEEDS YOUR TEST |
| T09 | Report RAM usage | Regression guard (static + unit: "show RAM usage" still routes) — NEEDS YOUR TEST |
| T12 | Natural pause of about two seconds | Regression guard (static: default 2.5 s) — NEEDS YOUR TEST |
| T15 | Lock Windows | Regression guard (static) — NEEDS YOUR TEST |
| — | Shutdown only after confirmation | Fixed: a yes must be an exact yes (see S1) — NEEDS YOUR TEST |

## Critical failures
| ID | Test | Root cause (from the code) | Change | Status |
|---|---|---|---|---|
| T04 | Active application detection | (a) "close current application" acts on the app you were using, not Alya (round 1). (b) There was no way to ask "what app am I in": such questions went to the AI, which cannot see your windows, so it answered "no application". The exact reply you saw has not been traced to a log line. | New query "which app am I using" answers from the active window, ignoring Alya's own window and using the remembered app when Alya has focus. | PARTLY FIXED — NEEDS YOUR TEST. If it still says none, send the log. |
| T03b | Close File Explorer | The protected-name check refused any name containing "explorer" ("file explorer"). | "file explorer", "windows explorer", "file manager" now close File Explorer windows only. Bare "explorer" stays protected, and explorer.exe is never terminated. | FIXED IN CODE — NEEDS YOUR TEST |
| T08 | Screenshot | The reply named a folder, but the file was not found there. Code now uses your real Pictures folder (follows OneDrive/moved folders), writes to Pictures\Alya\Screenshots, reads the file back, and reports the exact path. I did not prove that the earlier save failed; this change makes the location and checks explicit. | alya_screenshot.py | FIXED IN CODE — NEEDS YOUR TEST |
| T11 | "Open Notepad, then tell me how much RAM is available" | The request was split into steps, but the RAM question was not a recognised step, so Alya refused the whole list and opened nothing. | RAM/CPU/GPU questions are now plan steps; Notepad opens and its window is waited for. | FIXED IN CODE — NEEDS YOUR TEST. NOT DONE: typing into Notepad as a plan step ("open Notepad and type hello") is not supported yet. |
| T13 | Speech interruption | The phrase you spoke while Alya talked was discarded by the "busy" gate, even after you interrupted her. | After an interruption, the next phrase is kept. Speech still stops immediately (existing barge-in). | FIXED IN CODE — NEEDS YOUR TEST. Echo protection beyond the existing gate is NOT added. |
| T14 | Explain RAM vs storage | "ram" and "storage" anywhere in a sentence sent it to the RAM/storage report, so the AI never answered. | Status reports only for requests about this computer (alya_plan.is_system_status_request). Explanations go to the AI. | ROUTING FIXED — NEEDS YOUR TEST. The Groq answer itself has NOT been verified live (needs your key and a live call). |
| T10 | GPU monitoring | No GPU code existed. | alya_gpu.py reads nvidia-smi. Name and memory are shown when reported; utilisation and temperature are shown as "not reported" when the driver returns N/A. Nothing is invented. | IMPLEMENTED — NEEDS YOUR TEST. Quadro K620 utilisation may be N/A depending on driver. |
| S1 | Shutdown and other confirmations | Any phrase starting with "ok" or "okay" confirmed a pending action (e.g. "ok, tell me the RAM" could confirm a shutdown). | Only exact yes words confirm (alya_plan.is_strict_yes). Cancel, timeout (60 s) unchanged. | FIXED IN CODE — NEEDS YOUR TEST |

## Automated tests (not Windows)
- 354 collected: 352 run and pass, 2 skipped (live Groq test; Windows credential test).
- Unit: strict yes, interruption rule, status-request routing, current-app routing, Explorer protection, screenshot save/verify, GPU parsing.
- Mocked: GPU summary with fake nvidia-smi output; screenshot failure path.
- Static regression guards: the nine passing tests and shutdown confirmation (read from alya.py).

## Your Windows checklist (round 2)
1. "Alya, which app am I in?" while Notepad is in front. Expect: Notepad.
2. Open File Explorer, then say "Alya, close file explorer". Expect: the window closes; the desktop and taskbar stay.
3. "Alya, take a screenshot." Expect a path under Pictures\Alya\Screenshots. Open that file.
4. "Alya, open Notepad, then tell me how much RAM is available on my computer." Expect: Notepad opens, then the RAM answer.
5. "Alya, explain the difference between RAM and storage." Expect a spoken explanation (needs internet and your key).
6. "Alya, shut down the computer." Expect a question. Say "ok, tell me the RAM" — the shutdown must NOT happen. Say "no" to cancel.
7. "Alya, GPU usage." Expect the Quadro K620 name and memory; utilisation may say not reported.
8. Start talking while Alya is speaking. Expect her to stop and answer your new request.
