# Test ledger — Alya 3.0 build

Labels: AUTOMATED = run in the build sandbox (Linux). WINDOWS = needs your PC; not run here.
Nothing marked WINDOWS has been run.

## Results (build sandbox)
- 443 tests ran: 439 passed, 4 skipped. The 4 skips need Windows or a live key:
  the live Groq test, the Windows credential test, the Windows close-all placeholder, and the Windows drive test.
- 18 new tests (tests/test_round3_conversations.py): AUTOMATED with a real SQLite file. 'Restart' = close and reopen.

## Built in this release
| Capability | Status |
|---|---|
| Persistent conversations: stable IDs, titles, ordered messages, restart recovery (H01-H08) | AUTOMATED passed |
| Independent conversations (H09) | AUTOMATED passed |
| Rename and delete with confirmation (H10, H11) | AUTOMATED passed. WINDOWS: not run |
| Search of titles and messages (H12, H13) | AUTOMATED passed |
| Long conversations are paged, not loaded whole (H14) | AUTOMATED passed |
| Failed writes cannot duplicate or corrupt history (H15, H16) | AUTOMATED passed |
| Empty conversations (H19) | AUTOMATED passed |
| Identical repeat within seconds is not stored twice (H20) | AUTOMATED passed |
| Chat history separate from personal memory (H17, H18) | AUTOMATED passed |
| Voice or typed commands: new chat, list, open by number, search, rename, delete | AUTOMATED passed (commands). WINDOWS: NOT RUN |
| Every chat turn is recorded in the current conversation | Static check passed. WINDOWS: NOT RUN |

## Already in the project before this release (not re-tested here)
These were found during the audit. This release does not change them.
- Intent categories and safety flags for hypothetical, quoted, future, negated and cancellation messages (alya_interpret).
- Tool permission by message category, so only actions may change things (alya_tools.permits).
- Task manager with cancel-all, cancel-latest, supersede and the destructive-task rule (alya_tasks).
- Research with source addresses and safety checks (alya_research), and the research tool (web_research).
- Document reader (alya_docs), drive list and disk-space tools (list_drives, disk_space), file index, memory.

## Not built in this release (honest list)
- Sidebar and conversation list in the interface: NOT IMPLEMENTED.
- Offline model benchmark (Ollama, Qwen3 1.7B): NOT RUN. Needs Ollama and a model download on your PC.
- Routing the cloud provider manager (alya_providers) into the chat path: NOT DONE.
- Research summaries that compare sources and cite them: NOT DONE beyond the existing research tool.
- File-search across E: and other drives: NOT DONE. The index still scans home folders only.
- ZIP inspection and safe extraction review: NOT VERIFIED. alya_docs mentions ZIP, PDF and Word; not tested here.
- Image understanding, screen clicking, multi-step desktop verification, voice improvements: NOT IMPLEMENTED in this release.

## Your Windows checklist (conversations and regressions)
1. Say: new chat. Then say: list my conversations. Expect a list with your current conversation first.
2. Type a question, then say: new chat. Then say: list my conversations, and open the first one by number (open conversation 2). Expect the earlier question to come back.
3. Say: rename this conversation to Test talk. Then say: search my conversations for test.
4. Say: delete this conversation. Say: no. Expect nothing deleted. Repeat and say: yes. Expect it deleted.
5. Quit Alya completely, start it again, and say: list my conversations. Expect the same list as before the restart.
6. Regression: open Notepad; say: shut down the computer, then: ok tell me the RAM (no shutdown), then: no.
