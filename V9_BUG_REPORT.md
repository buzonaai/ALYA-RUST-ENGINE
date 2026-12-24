# Alya V9 - bug report

Status key: FIXED = code changed and covered by an automated test.
MITIGATED = partly addressed; a physical test is still needed.
OPEN = not changed. Needs physical logs or hardware to diagnose.

I do not have your physical test logs. The causes below come from reading the V9 code. Each one
points to the line of logic that produces the reported behaviour. Please send `%APPDATA%\Alya\alya.log`
(written by V1.0) along with the phrases that failed, so the remaining causes can be confirmed.

| ID | Reported symptom | Root cause (from code) | Status | Covered by |
|---|---|---|---|---|
| B1 | Alya behaves as if she has no memory | The model's instructions were built without memories. Memories were only visible if the model happened to call the recall tool. | FIXED | test_remembered_fact_reaches_the_model_after_a_restart |
| B2 | Compound commands don't work ("open A, B and C") | handle() routed the whole sentence to one tool. "open X" was handled by an older code path that runs immediately, not by the router, so it could not be planned. | FIXED | test_three_applications_run_in_order_with_one_summary, test_roman_urdu_compound_runs_both_parts |
| B3 | "Delete example.txt" fails | The delete pattern required the word "file" or "folder". The phrase fell through to the model, which had no reliable path to a delete. | FIXED | test_delete_phrases_route_to_delete |
| B4 | Deletion not reliable or verified | Files moved to a private folder in the home directory, not the Recycle Bin. Success was reported without checking the file was gone. | FIXED (needs send2trash installed for the Recycle Bin; fallback is labelled) | test_recycle_moves_the_file_and_says_where, test_recycle_reports_failure_when_file_is_still_there |
| B5 | Misunderstands commands when accent changes | Speech recognition is unchanged. V1.0 normalises fillers, punctuation and wake words, and refuses unknown app names instead of guessing. It does not change how the audio is recognised. | MITIGATED | test_fillers_and_leading_words_are_removed, test_an_unknown_app_name_in_a_compound_is_reported_not_guessed |
| B6 | Urdu and Roman Urdu not understood | No Urdu vocabulary or language detection existed. Speech input is English-only (WHISPER_LANG = en). | MITIGATED: text vocabulary added and tested. Urdu speech recognition is NOT enabled. | test_roman_urdu_commands, test_language_detection |
| B7 | Concern that Alya closes herself | No refusal for bulk targets ("all applications") or for protected names in voice commands. | FIXED (refusal). Process-level termination still uses the V8/V9 protected list. | test_close_all_is_refused_and_nothing_is_closed, test_protected_process_names_are_never_closed |
| B8 | Alya stops speaking mid-response | Barge-in fires when the microphone level rises above a ratio of the echo level (BARGE_RATIO). Her own speech through speakers can do that, and there is no check that the sound is actually words. | MITIGATED: each interruption is now logged with its level and limit, so the cause can be seen in a physical test. Thresholds NOT changed without measurements. | Logging only; see PHYSICAL_TEST_PLAN.md section 12 |
| B9 | A single "stop" in noise halts speech | STOP_RE matches the single word "stop" from speech recognition. Noise transcribed as "stop" would stop her. | OPEN. Needs physical logs to confirm. | - |
| B10 | Screenshots sent without clear consent | AUTO_SCREEN defaulted to "always". | FIXED in V9. V1.0 adds a visible notice whenever a screenshot is sent. | test_screen_is_not_sent_by_default, test_a_screen_question_shows_a_notice_before_the_screenshot_is_sent |
| B11 | No proactive behaviour | No background checks existed beyond Gmail and WhatsApp. | FIXED: battery, memory and processor checks with reasons, cooldowns and quiet hours. | test_monitor_tick_announces_with_a_reason, test_quiet_hours_wrap_past_midnight |
| B12 | Memory cannot be corrected by voice | Only "update my memory of X to Y" was routed. "update my preference to blue" was not. | OPEN for the "preference" wording. Use "update my memory of X to Y". | test_update_memory_tool (V9) |
| B13 | Wildcard or vague deletes | No check for descriptions such as "all temporary files". | FIXED (refused with an explanation) | test_broad_delete_is_refused |
| B14 | A failed database write could be reported as success | Errors were not guaranteed to surface. | FIXED: the write error reaches the user as a failure. | test_failed_write_is_never_reported_as_remembered |

## Issues found while building V1.0 (fixed before delivery)
- A Roman Urdu sentence with two verbs ("Chrome kholo aur Discord band karo") produced a wrong, unsafe
  clause. Fixed by splitting before translating.
- A trailing full stop stopped verb-final sentences from being reordered. Fixed.
- A wake word followed by "hey" was not removed. Fixed.
- An unknown name inherited a verb from a list and would have been opened. Fixed by checking names before a compound acts.
