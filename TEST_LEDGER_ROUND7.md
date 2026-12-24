# Test ledger — Round 7 (Milestone 1: reliable desktop control and action verification)

AUTOMATED = decision logic with fake clocks and fake checks, run in the build sandbox. Not Windows results.
WINDOWS = real Windows behaviour. NOT RUN here.

## Milestone 1 status
| Item | Status |
|---|---|
| Shared action verifier: checked action waits for real evidence, never claims success without it | AUTOMATED passed (13 tests in tests/test_round7_verify.py) |
| Content changes (typing) attempted once; a failed check is reported, never repeated | AUTOMATED passed |
| Stop/cancellation honoured before an action and during every wait | AUTOMATED passed |
| Typing verified: the text must appear in the window's edit control | Logic AUTOMATED passed. WINDOWS: NOT RUN |
| Reading text from a window's edit control (WM_GETTEXT) | Code written. WINDOWS: NOT RUN (a skipped placeholder test exists) |
| Honest reply when a window's text cannot be read | AUTOMATED (wiring check). WINDOWS: NOT RUN |
| Click verification (did the click change the screen?) | NOT IMPLEMENTED. No UI Automation library is installed; this needs a decision (see below) |
| Key-press verification | NOT IMPLEMENTED |
| Retry of clicks and focus recovery | NOT IMPLEMENTED |

## Previously existing verification (unchanged)
- App launch waits for a new window or process before reporting success.
- Minimize, maximize and restore check the real window state (IsIconic, IsZoomed).
- Closing windows checks whether they actually went away.

## Test totals
467 ran: 462 passed, 5 skipped. Skips: live Groq test, Windows credential test, Windows close-all placeholder,
Windows drive test, Windows edit-text placeholder.

## Your Windows checklist (Round 7)
1. Open Notepad, click in its text area, then say: type hello world. Expect no message: the text is in Notepad.
2. Open WordPad (or another app with a plain text area) and say: type hello. Expect "I typed it..." only if its text
   cannot be read. Record what it says.
3. Open a browser, click into the address bar, then say: type hello. Expect the honest message if its text is not
   readable. Record what it says and whether the text appeared.
4. Regression: open Notepad; say: minimize current window; say: restore all windows.
