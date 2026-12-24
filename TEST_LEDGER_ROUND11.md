# Test ledger — Round 11 (Rust voice engine source)

Nothing in this round is compiled or run on hardware. Rust was not available in the build sandbox.

| Item | Status |
|---|---|
| Rust source written: capture, VAD, barge-in, cancellation, WAV I/O, protocol | SOURCE ONLY. NOT COMPILED |
| Rust unit tests (resampling, WAV round trip, stop/generation rules) | WRITTEN. NOT RUN. Run by the GitHub workflow |
| GitHub Actions build of alya_voice_engine.exe | WRITTEN. NOT RUN |
| Python static checks: files exist, protocol names match, VAD constants present | AUTOMATED passed |
| Python helper engine_executable() returns None when no executable exists | AUTOMATED passed |
| Engine starts, captures real audio, detects speech end, plays, interrupts, cancels, recovers after crash | NOT TESTED. Needs a built executable and your PC |
| Integration into Speaker and capture paths | NOT DONE |
| Installer change to include the executable | NOT DONE |
| Latency, CPU and RAM measurements | NOT MEASURED |

Suite: 511 ran; 510 passed; 8 skipped (live Groq, Windows credential, Windows placeholders, real-speech tests).

## Next steps
1. Push the repository to GitHub and run the workflow "build-voice-engine". Send me the log, and download the
   artifact alya_voice_engine.exe.
2. Send me the executable and the log. If compilation fails, send the compiler errors and I will fix them.
3. Then the engine is wired into alya.py behind a switch, with Python audio as the fallback.
