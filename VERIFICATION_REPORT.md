# Alya V1.0 - verification report

Categories follow the V1.0 specification, section 15.

## 1. Automated tests passed
152 of 152 (see TEST_REPORT.md for what each file covers and what is not covered).

## 2. Automated tests failed
None at delivery. Several issues found during development (automated failures and manual checks) were fixed before the final run.

## 3. Implemented but not physically tested
- Compound commands (automated: yes; physical speech: no).
- Memory across restarts (automated with a real database file: yes; on Windows: no).
- File deletion and permanent delete (automated with temp folders and a stand-in Recycle Bin: yes; real Recycle Bin and open-file errors: no).
- Refusals: close all, protected names, high-risk parts, negation (automated: yes; spoken: no).
- Background monitor (psutil reading tested on Linux; Windows battery and processes: no).
- Reply language and screenshot notice (automated: yes; spoken and visible on Windows: no).
- Gmail read-only and WhatsApp alerts (carried over from V9; tested with fake services only).
- Groq retries and fallback (carried over; tested with fake client only).

## 4. Requires your account or hardware
- Groq API key (live calls).
- Ollama with an installed model (live local answers).
- Gmail: Google Cloud client file and sign-in approval.
- WhatsApp: Windows notification access, and a test whether unpackaged Python can read notifications on your Windows build.
- Microphone, speakers, and the physical tests in PHYSICAL_TEST_PLAN.md.
- The Recycle Bin library (send2trash) on Windows, installed by setup.bat.

## 5. Known limitations
- Accent recognition: speech-to-text is unchanged. Typed commands and spoken commands with clear wording are handled better; heavy accents are not measured.
- Urdu speech: recognition is English only. Urdu text in the window is understood. Urdu speech output exists for Urdu-script sentences but is untested.
- Mid-answer cut-offs: root causes are candidates from the code (barge-in on loudness). Logging is in place; the fix needs measurements.
- Memory: duplicates of near-identical wording are refused; contradictions ("I moved to Y") are not detected; no conversation summaries.
- Gmail is read-only: no drafting or sending. Summaries use Gmail's short preview text.
- WhatsApp: Windows notifications only (sender and short preview). Full chats are not readable this way. The Business API is not used.
- Deletion fallback: without send2trash, files go to a labelled folder in your home directory, not the Recycle Bin.
- Not built: calendar, weather, browser form-filling, screen text reading (OCR), Wi-Fi and Bluetooth control, settings window, tray, start with Windows.
- Packages are minimum versions, not pinned: this environment cannot check PyPI.
