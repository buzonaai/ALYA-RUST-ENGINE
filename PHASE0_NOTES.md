# Alya 1.0.1: Phase 0 instrumentation (baseline measurement)

## What this adds
- alya_timeline.py (new). Timing marks. OFF unless the environment variable ALYA_TIMELINE is 1.
  Writes one JSON line per event to %APPDATA%\Alya\timeline.jsonl (override: ALYA_TIMELINE_PATH).
  Stores only stage names, numbers, booleans and short tool or model names. Never stores transcripts,
  typed text, tool arguments, file paths or screen content.
- alya_replay.py (new). Development only. Loads a folder of mono 16-bit WAV clips plus manifest.csv
  (columns file,expected), computes word error rate, and runs a replay loop. Alya does not import it.
- alya.py (14 edits, see alya_py_phase0.diff). Each edit is one or two lines that call the marks.
  Every call is non-fatal: if timing fails, Alya carries on.
- tests/test_phase0.py (new, 18 tests). The original 180 tests are unchanged and still pass.

## Stages recorded (one voice turn)
phrase_captured (turn starts) > dispatch > command_ready (after the merge wait) >
route_tools / route_local (local routers) > tool_start / tool_end (local or cloud tool) >
stt_request / stt_response (speech-to-text) > agent_start / agent_response (non-streamed cloud call) >
llm_request / llm_first_token (streamed chat) > tts_request > playback_start (first audio).

## How to run the baseline on your PC
1. Keep Alya closed. Run setx ALYA_TIMELINE 1, then open a new window.
2. Start Alya. Speak your 30 test phrases (10 commands, 10 questions, 5 screen questions,
   5 Urdu or Roman Urdu), each three times, in the same room and with the same microphone.
3. Close Alya. Run: .venv\Scripts\python.exe alya_timeline.py summarize "%APPDATA%\Alya\timeline.jsonl"
4. Keep the file and the summary. Compare later runs against it.
5. Turn it off again with: setx ALYA_TIMELINE 0

## Rollback
- Restore alya.py from the original Alya_v1.0.1.zip.
- Delete alya_timeline.py, alya_replay.py and tests\test_phase0.py.
- Run setx ALYA_TIMELINE 0 (or remove the variable).

## Known limits (be honest about these)
- Not run on Windows. The sandbox has no Windows, no internet and no Alya dependencies, so the Alya
  edits were checked by compiling and by the existing test suite (which loads Alya through stubs).
- Speech start is not measured. The clock starts when the recogniser hands over the phrase, which is
  after the pause, so the time spent in the pause is not counted.
- Typed commands are not timed. Compound commands ("A, B and C") are not timed per part.
- The replay loop is not yet connected to Alya's microphone path. A small development script on the
  PC will do that in the next step (it needs the real dependencies).
- Tool timing is paired in order, so overlapping tools are approximate.
