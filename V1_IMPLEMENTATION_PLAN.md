# Alya V1.0 - implementation plan and status

## Done in this release (each item is covered by automated tests unless marked)

1. Audit: V9_ARCHITECTURE_AUDIT.md and V9_BUG_REPORT.md.
2. Memory in the model's instructions: memories relevant to each question are added before the answer.
3. Compound commands: split, translated per clause, every part checked first, run in order, one summary.
   Nothing runs if any part is unclear or needs its own yes.
4. Speech understanding (text level): filler and wake-word removal, punctuation, Roman Urdu and Urdu
   vocabulary, negated dangerous commands refused, language detection.
5. File deletion: routed phrases, Recycle Bin via send2trash with a check afterwards, separate permanent
   delete limited to personal folders with spoken confirmation, refusal of wildcard and broad requests,
   refusal of main folders, Windows and program folders, and Alya's own files.
6. Protection: refusal of bulk close and protected names, Alya quits only on an explicit command.
7. Permissions: every tool has a risk level (low, medium, high). Unknown tools default to high.
   A test fails if a new tool is added without one.
8. Proactive monitor: battery, memory and processor checks with the observation and reason,
   per-topic cooldowns, quiet hours (urgent alerts still speak), no invented readings.
9. Reply language: follows a chosen preference (English, Urdu, Roman Urdu) or the user's own language.
10. Screen notice: a visible chat notice whenever a screenshot is sent.
11. Logging: rotating log file, secrets redacted, barge-in events recorded with levels.
12. Settings: `alya_memory.py set|get|prefs` for monitor and language settings.

## Not done (with reasons)

- Speech-recognition accuracy for accents: needs physical testing with a recogniser change; not attempted blind.
- Urdu speech recognition: the recogniser is set to English. Enabling Urdu needs a physical test first.
- TTS interruption fix: thresholds are not changed without measurements. Logging is in place.
- Contradiction detection in memory, and conversation summaries: not built.
- Gmail drafting and sending with approval: not built. Gmail stays read-only.
- Google Calendar, weather, form-filling in browsers, Wi-Fi and Bluetooth control: not built.
- OCR and active-window reading of the screen: not built.
- Start with Windows, tray icon, settings window: not built.
- WhatsApp Business API: not built. Only the Windows notification route exists.
