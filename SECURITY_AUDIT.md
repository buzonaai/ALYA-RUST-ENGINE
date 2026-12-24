# Security audit: Alya 1.0.1 (Phase 0 copy), 17 December 2026

Scope: every place Alya runs a command, starts a program, types or presses keys, moves or deletes files,
or changes system state. Method: static reading of alya.py and alya_*.py, then tests. The audit did not
run Alya on Windows.

| ID | Where | Finding | Severity | Status | Test |
|---|---|---|---|---|---|
| S1 | t_press_keys, t_type_text, try_local 'type' and 'press' | Keys and text reach the keyboard with no confirmation. The Windows key is allowed, so 'press win r', type a command, 'press enter' runs an arbitrary program. Works through voice, the model tool call and the compound path. | Critical | FIXED: the guard runs in every executor; Windows key refused; terminals and Run box refused; unknown window refused. | Wiring + unit |
| S2 | launch_app (Windows) | Target passed to 'cmd /c start' with no validation. Not reachable today because the raw name only reaches cmd if shutil.which finds an existing executable, but there was no defence in depth. | Medium | FIXED: targets validated; shell characters refused. | Unit + wiring |
| S3 | PowerShell launch fallback | Command text built by string concatenation with only single quotes escaped. Typographic quotes could break out. | Medium | FIXED: target passed as an environment variable. | Unit + wiring |
| S4 | alya_security.run (run_command) | Fixed argument lists, shell=False, ping host validated. | None | Verified safe. | Existing tests |
| S5 | _run_compound | Checks risk and confirmation for every part before running any part; all-or-nothing. | None | Verified. Now also covered by S1 guard. | Existing tests |
| S6 | t_write_file | Never overwrites: adds _1, _2 to the name. | None | Verified. | Reading |
| S7 | Confirmation of pending actions | A stored action runs only after yes; the request expires after 60 seconds. | None | Verified. | Reading |
| S8 | Alt+F4 and Ctrl+W via press_keys or close_tab | Can close a window and lose unsaved work with no confirmation. | Low | OPEN: decision needed (confirm, or keep). | — |
| S9 | Typing into password fields | Not checked. Alya does not read field values. | Low | OPEN: review in Phase 4 with UI Automation. | — |
| S10 | Vision and text sent to cloud providers | Screenshots are sent only on request (existing). The reply does not yet say which provider received the request. | Low | OPEN: Phase 2 adds this. | — |

Limits of this audit: Gmail, WhatsApp and memory code were not reviewed line by line. The Windows
foreground-window lookup is untested on Windows, so until it is tested typing and key presses are refused
(fail closed) on your PC.
