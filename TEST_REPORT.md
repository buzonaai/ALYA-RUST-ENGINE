# Test report — Alya 2.0 (this build)

Command: python -m unittest discover -s tests   (run from the project folder)
Environment: Linux sandbox, Python 3.12. NOT run on Windows. NO live API calls were made.

| Suite | Kind | Tests | Result |
|---|---|---|---|
| Alya 1.0.1 shipped suite (8 files) | mocked / stubbed | 180 | pass |
| Phase 0 timing and replay | mocked | 18 | pass |
| Phase 1 guards, transcript, voice detector | unit | 24 | pass |
| Phase 1 security wiring (reads alya.py) | static | 6 | pass |
| Provider manager, streaming, errors, settings, ledger, credentials, CLI | mocked (fake network) | 40 | pass |
| Provider real HTTP against a local server on 127.0.0.1 | local server | 8 | pass |
| Milestone 1 bridge, credential fallback, chat-path wiring (mocked; wiring is read from alya.py) | mocked / static | 13 | pass |
| Live Groq connection | LIVE | 1 | SKIPPED: needs ALYA_LIVE_TESTS=1 and GROQ_API_KEY on your PC |
| Windows Credential Manager round trip | WINDOWS | 1 | SKIPPED: runs automatically on Windows |
| Total | | 291 | 289 pass, 0 fail, 2 skipped |

## Not tested
- Windows: credential storage, the active-window check, the microphone, hotkeys, startup time, memory use.
- Live APIs: Groq, OpenAI, any other provider.
- Performance: no latency or memory measurements have been taken.

## What you can run on your PC
1. python -m unittest discover -s tests       -> expect 276 pass, 2 skipped on Windows, 1 of those (the Windows
   credential test) runs and should pass.
2. python -m alya_providers key set groq      -> paste your key (hidden).
3. python -m alya_providers test groq         -> expect "connected". Send me the output if it fails.
4. set ALYA_LIVE_TESTS=1 and run the tests again -> the live Groq test runs too.

## Not verified by these tests
- The chat-path branch in alya.py is verified by reading the source (static tests), not by running Alya.
  The first real run must happen on your PC with PROVIDER_LAYER = True.
