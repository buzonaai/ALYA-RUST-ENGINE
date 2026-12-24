# Test ledger — Round 10 (voice-engine bridge; Rust engine not built)

AUTOMATED = run in the build sandbox. The engine used by these tests is a fake Python process that speaks the
protocol; no audio device, no Rust, no Windows.

## Results
| Test | Status |
|---|---|
| Missing engine: Python audio is used | AUTOMATED passed |
| Engine reports ready: available | AUTOMATED passed |
| Hanging engine: times out, is killed and reaped | AUTOMATED passed |
| Wrong protocol version: refused | AUTOMATED passed |
| Play is acknowledged with the same generation | AUTOMATED passed |
| Events from before a stop are dropped | AUTOMATED passed |
| Current-generation events are kept | AUTOMATED passed |
| Engine crash marks the bridge unavailable; callers fall back | AUTOMATED passed |
| Sending to a dead engine does not raise | AUTOMATED passed |
| Rust engine: compiles, plays audio, captures, VAD, interruption, playback scheduling | NOT BUILT. Not testable in this sandbox |
| Windows audio capture and playback through the bridge | NOT RUN |
| Latency before and after with a Rust engine | NOT MEASURED. No engine exists to measure |

Suite: 506 ran; 498 passed; 8 skipped (live Groq, Windows credential, Windows placeholders, real-speech tests).

## What is needed to finish the Rust engine
1. A Rust toolchain (rustup plus Visual Studio Build Tools) on a machine with network access, or a build machine
   that produces a prebuilt alya_voice_engine.exe.
2. Compile feedback from you or that machine, since code written here cannot be compiled here.
3. Then the engine can be wired into the speaker and capture paths behind a switch, with the Python audio kept as
   the fallback.
