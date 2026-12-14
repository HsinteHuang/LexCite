import io
import pathlib
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import nightly  # noqa: E402

REPORT = {"total": 2, "public_count": 2, "removed_count": 0, "error_count": 0, "unchecked_count": 0}


class TestNightly(unittest.TestCase):
    def _run(self, report=REPORT, check_exc=None, sync_code=0, sync_exc=None, argv=("--limit", "20")):
        calls = {}

        def fake_check(cases_dir, force):
            calls["check"] = (cases_dir.as_posix(), force)
            if check_exc:
                raise check_exc
            return dict(report)

        def fake_sync(args):
            calls["sync"] = args
            if sync_exc:
                raise sync_exc
            return sync_code

        out = io.StringIO()
        with patch("process_deletions.check_cases_via_jdoc", fake_check), patch("daily_sync.main", fake_sync), \
                patch("opendata_sync.load_local_env", lambda: None), redirect_stdout(out):
            code = nightly.main(list(argv))
        return code, calls, out.getvalue()

    def test_both_ok(self):
        code, calls, out = self._run()
        self.assertEqual(code, 0)
        self.assertEqual(calls["sync"], ["--limit", "20"])  # options go to daily_sync
        self.assertIn("NIGHTLY check_cases=0 daily_sync=0", out)

    def test_check_failure_does_not_block_sync(self):
        code, calls, out = self._run(check_exc=RuntimeError("auth"))
        self.assertIn("sync", calls)
        self.assertEqual(code, 1)
        self.assertIn("NIGHTLY check_cases=1 daily_sync=0", out)
        code, _, out = self._run(report={**REPORT, "removed_count": 1})
        self.assertEqual(code, 2)

    def test_sync_failure_reported(self):
        code, _, out = self._run(sync_code=3)
        self.assertEqual(code, 3)
        code, _, out = self._run(sync_exc=RuntimeError("drive"))
        self.assertEqual(code, 1)
        self.assertIn("NIGHTLY check_cases=0 daily_sync=1", out)

    def test_force_passed_to_check(self):
        _, calls, _ = self._run(argv=("--force",))
        self.assertTrue(calls["check"][1])


if __name__ == "__main__":
    unittest.main()
