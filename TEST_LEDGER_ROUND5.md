# Test ledger — Round 5 (file index, file search, Explorer context)

Labels: REAL-FILESYSTEM = real temporary folders and a real SQLite index (run in the build sandbox, Linux).
WINDOWS = needs your PC (skipped here). Nothing marked WINDOWS has run.

| ID | Test | Status |
|---|---|---|
| F01 | Discover all drives | Linux: returns the root only (passes as a stub). WINDOWS: NEEDS YOUR TEST (drive letters, types, free space) |
| F02 | Discover Desktop files | REAL-FILESYSTEM passes. WINDOWS: NEEDS YOUR TEST on your real Desktop (OneDrive-moved folders are NOT followed yet) |
| F03 | Discover Downloads files | REAL-FILESYSTEM passes. WINDOWS: NEEDS YOUR TEST |
| F04 | Discover Documents files | REAL-FILESYSTEM passes. WINDOWS: NEEDS YOUR TEST |
| F05 | Discover deeply nested folders | REAL-FILESYSTEM passes (60 levels) |
| F06 | Exact filename search | REAL-FILESYSTEM passes |
| F07 | Partial filename search | REAL-FILESYSTEM passes |
| F08 | Extension search | REAL-FILESYSTEM passes |
| F09 | Approximate description ("notepad file about AI") | REAL-FILESYSTEM passes. "notepad" means .txt files; the rest is matched against names |
| F10 | Modification-date search | REAL-FILESYSTEM passes |
| F11 | File-size search | REAL-FILESYSTEM passes |
| F12 | Document-content search | PASSES for plain text. PDF and Word: code present, NOT tested (no sample files). Only the first 300 files and 1 MB per text file are read |
| F13 | Identify parent directory | REAL-FILESYSTEM passes |
| F14 | Reveal the file's location in Explorer | NOT IMPLEMENTED as a command. The index returns the real path; no Explorer reveal is wired |
| F15 | Detect new files | REAL-FILESYSTEM passes |
| F16 | Detect renamed and moved files | REAL-FILESYSTEM passes (real rename and real move). Rename keeps the same record |
| F17 | Detect deleted files | REAL-FILESYSTEM passes |
| F18 | Detect duplicates | REAL-FILESYSTEM passes (same name and size, confirmed by SHA-1 for files up to 64 MB) |
| F19 | Resume interrupted indexing | REAL-FILESYSTEM passes (stopped after 2 folders, resumed, all 12 files indexed) |
| F20 | Restart and retrieve indexed results | REAL-FILESYSTEM passes (index closed and reopened). WINDOWS: NEEDS YOUR TEST after restarting Alya |

Application-level (real files, real index):
- "Where is my portfolio" returns the real path: PASS. Several matches are listed, not guessed: PASS.
- A deleted file is never reported: PASS. Content question reads only what it can: PASS.
- Index status and background job complete without blocking: PASS. Routing sends file requests to the index: PASS.

Not done this round (reported, not claimed):
- What folder am I in (reads the active Explorer location): NOT implemented.
- Open, rename, copy, move or delete through Explorer: NOT implemented beyond existing close and move tools.
- Persistent multi-conversation history, sidebar, rename, delete and search: NOT implemented (see changelog audit).
- Sending extracted document passages to Groq: NOT implemented.
- Interface changes (sidebar, settings): NOT implemented.

Performance (build sandbox, Linux, 5,000 small text files in 50 folders, nested 2 levels):
```
files created: 5000
first full scan: 0.07 s for 5000 files (101 folders)
name search over 5000 rows: 2.4 ms, 20 matches
incremental rescan, nothing changed: 0.05 s (new=0, changed=0)
index file size: 1516 KB
```

Your Windows checklist (round 5):
1. "Alya, find my <a file you know by a few words>". Expect the real path.
2. "Alya, where is my latest portfolio" (if you have one). Expect the matching files, most recent first.
3. "Alya, refresh my file index", wait, then "Alya, file index status". Expect a file count.
4. Add a file to Downloads, refresh, and find it by name.
5. Restart Alya and repeat step 1.
