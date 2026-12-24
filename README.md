# Alya 2.0 Phase 1 (partial build)

See CHANGELOG.md (what changed and what is not done), SECURITY_AUDIT.md (findings and status) and
TEST_REPORT.md (exact test counts and what was not tested).

Run the tests from this folder:
    python -m unittest discover -s tests

To check the timing marks after a voice session (Phase 0; off unless ALYA_TIMELINE is 1):
    python alya_timeline.py summarize "%APPDATA%\Alya\timeline.jsonl"
