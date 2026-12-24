# Changed files (relative to Alya 1.0, the build you installed)

## New files
- alya_env.py - the Python 3.12 (64-bit) rule, used by alya.py and the installer checks
- verify_install.py - imports every package and reports each failure with its name, error and fix
- requirements-optional.txt - Spotify, YouTube, precise volume, brightness and local AI packages
- INSTALL.md - beginner installation guide
- DEPENDENCY_REPORT.md - root causes and the dependency decisions
- tests/test_install.py - installation rules and verification tests (28 tests)

## Changed files
- requirements.txt - PyAudio pinned to 0.2.14; pygame replaced by pygame-ce 2.5.8; optional packages removed from the required list
- requirements-optional-windows.txt - comment updated (WhatsApp alerts; failure stays off)
- setup.bat - rewritten: finds Python 3.12 64-bit, rebuilds a wrong venv, installs with --only-binary for compiled packages, shows pip output, runs the verification, stops on any failure
- run_alya.bat - checks the venv uses Python 3.12 64-bit; clear messages for missing or wrong environments; CRLF line endings
- alya.py - Python version check at start-up (alya_env); install hints point to setup.bat and the .venv; version 1.0.1
- README.md - install section points to INSTALL.md; version 1.0.1
- TROUBLESHOOTING.md - installation section added
- CHANGELOG.md - 1.0.1 entry
- PHYSICAL_TEST_PLAN.md - section 0 (installation) added
- TEST_REPORT.md - rewritten for 180 tests

## Unchanged
All other modules (alya_memory.py, alya_gmail.py, alya_notifications.py, alya_security.py, alya_monitor.py,
alya_intents.py, alya_files.py, alya_log.py, alya_modes.py, alya_assist.py, alya_resilience.py) and the
existing test suites.
