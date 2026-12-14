#!/usr/bin/env python3
"""
LexCite nightly entry point: one Cloud Run Job (lexcite-jdoc-check) and one Cloud
Scheduler trigger (00:30 Asia/Taipei) run both nightly tasks, so the project stays
within Cloud Scheduler's 3 free jobs.

  1. Site check (item 16/16-1): is every site case and citation still public? (~41 JDoc calls)
  2. Daily sync (item 17): JList + JDoc -> Drive LexCite/sync/

Step 2 runs even when step 1 fails. The run exits non-zero when either step does, so the
Cloud Monitoring alert fires; the NIGHTLY log line tells which step failed:
  NIGHTLY check_cases=<code> daily_sync=<code>
check_cases codes: 0 all public, 1 could not run, 2 removed or error found.
daily_sync codes: see daily_sync.py (0 ok, 1 Auth/JList failed, 2 empty list, 3 work left).
Options after the script name are passed to daily_sync.py (e.g. --limit 20).
"""

from __future__ import annotations

import json
import pathlib
import sys
import traceback


def run_check_cases(cases_dir: pathlib.Path, force: bool) -> int:
    from process_deletions import check_cases_via_jdoc, summary_line

    try:
        report = check_cases_via_jdoc(cases_dir, force=force)
    except Exception as exc:  # noqa: BLE001 - reported, then the sync still runs
        print(f"CHECK_CASES_FAILED {type(exc).__name__}: {str(exc)[:300]}", flush=True)
        return 1
    print(summary_line(report), flush=True)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["removed_count"] == 0 and report["error_count"] == 0 else 2


def main(argv: list[str] | None = None) -> int:
    from opendata_sync import load_local_env

    import daily_sync

    load_local_env()
    argv = list(sys.argv[1:] if argv is None else argv)
    check_code = run_check_cases(pathlib.Path("src/data/cases"), force="--force" in argv)
    try:
        sync_code = daily_sync.main(argv)
    except Exception:  # noqa: BLE001
        traceback.print_exc(limit=3)
        sync_code = 1
    print(f"NIGHTLY check_cases={check_code} daily_sync={sync_code}", flush=True)
    return sync_code or check_code


if __name__ == "__main__":
    sys.exit(main())
