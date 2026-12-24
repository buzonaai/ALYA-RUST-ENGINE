# Test ledger — Round 9 (voice latency)

AUTOMATED = fake clock and fake engines (mocked network). These test decision logic only.
MEASURED = timed on your PC with real providers. NOT RUN in this build sandbox.

## Automated (sandbox)
| Test | Status |
|---|---|
| Fast primary voice is used | AUTOMATED passed |
| Timeout falls back to the next engine | AUTOMATED passed |
| Provider unavailable is classified | AUTOMATED passed |
| Repeated failure calls the provider once during cool-down | AUTOMATED passed |
| No engine available: offline voice takes over | AUTOMATED passed |
| Missing library is dead for good | AUTOMATED passed |
| Automatic recovery after the cool-down | AUTOMATED passed |
| Cool-down removes repeated timeouts | SIMULATED (fake clock): 3 sentences wait 6 s instead of 18 s |
| Long sentences are cut at a word boundary, nothing lost | AUTOMATED passed |
| New settings have safe defaults and ranges | AUTOMATED passed |
| Wiring: guarded chain, settings-based timeouts, telemetry marks | AUTOMATED passed |

Suite: 497 ran; 489 passed; 8 skipped (live Groq, Windows credential, Windows placeholders, and three real-speech
tests listed below).

## Not covered by automation (need your PC)
- Urdu speech quality, English speech quality, and interruption of real playback: skipped placeholders.
- Real latency before and after: MEASURED, not run.
- Rapid consecutive questions, switching voices, application shutdown during playback: manual tests.

## Measuring before and after on your PC
1. Set environment variable ALYA_TIMELINE to 1. Restart Alya. Ask one question that gets a three-sentence answer.
2. Send the timeline.jsonl file from Alya's data folder. Its events are: llm_first_token, sentence_ready, tts_request,
   tts_first_audio, tts_failed, tts_fallback, tts_skipped, playback_start, playback_end.
3. Compare: time from tts_request to tts_first_audio (provider speed), tts_failed and tts_skipped counts (failure
   protection), and playback_start from llm_first_token (time to first spoken audio).
4. Repeat with the neural voice switched off in settings, to see the fallback speed.

## Known limitations
- A 6-second neural-voice timeout can cut off a slow but working voice on a poor connection. Raise tts_edge_timeout
  in the voice settings if that happens.
- The cool-down is 60 seconds. During it, the fallback voice speaks.
- The first audio still waits for the first complete sentence; the cut only applies to very long sentences.
