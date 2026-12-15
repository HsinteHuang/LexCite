import gzip
import json
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_jid_index import encode_gz_jids, parse_gz_jids  # noqa: E402
from daily_sync import (  # noqa: E402
    EXIT_API_FAILED,
    EXIT_EMPTY_LIST,
    EXIT_INCOMPLETE,
    EXIT_OK,
    LocalStore,
    normalize_date,
    parse_jlist,
    run_sync,
)
from process_deletions import CST  # noqa: E402

A = "TPHM,115,上訴,1,20261201,1"
B = "TNDV,115,訴,2,20261202,1"
GONE = "SLDV,115,訴,3,20261203,1"
OLD = "TCEV,115,沙簡,4,20261120,1"


def jdoc_ok(jid: str) -> dict:
    return {
        "JID": jid,
        "JYEAR": "115",
        "JCASE": jid.split(",")[2],
        "JNO": jid.split(",")[3],
        "JDATE": jid.split(",")[4],
        "JTITLE": "請求損害賠償",
        "JFULLX": {"JFULLTYPE": "text", "JFULLCONTENT": "主 文\r\n上訴駁回。", "JFULLPDF": ""},
        "ATTACHMENTS": [{"TITLE": "附表.pdf", "URL": "https://example.invalid/a.pdf"}],
    }


class Clock:
    """Fake CST clock that advances a fixed step on every call."""

    def __init__(self, start: datetime, step: timedelta = timedelta(seconds=1)):
        self.t, self.step = start, step

    def __call__(self) -> datetime:
        now = self.t
        self.t += self.step
        return now


class TestDailySync(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        self.store = LocalStore(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, jlist, jdoc=None, start=datetime(2026, 12, 15, 0, 30, tzinfo=CST), **kw):
        def default_jdoc(_t, jid):
            if jid == GONE:
                return {"error": "查無資料，本裁判可能未公開或已從系統移除，若您曾經下載過本裁判，亦請您將其移除！謝謝！"}
            return jdoc_ok(jid)

        return run_sync(
            self.store,
            auth_fn=lambda: "T",
            jlist_fn=lambda _t: jlist,
            jdoc_fn=jdoc or default_jdoc,
            now_fn=Clock(start),
            sleep_fn=lambda _s: None,
            **kw,
        )

    def _files(self, sub: str) -> list[pathlib.Path]:
        return sorted((self.root / "sync" / sub).glob("*"))

    def test_dates_and_multi_day_lists(self):
        self.assertEqual(normalize_date("2026-12-7"), "2026-12-07")
        self.assertEqual(normalize_date("2026/1/2"), "2026-01-02")
        days = parse_jlist([{"date": "2026-12-7", "list": [A, "bad"]}, {"date": "2026-12-8", "list": [B]}])
        self.assertEqual(days, [("2026-12-07", [A]), ("2026-12-08", [B])])
        self.assertEqual(parse_jlist({"date": "2026-12-7", "list": []}), [("2026-12-07", [])])

    def test_full_night_writes_drive_layout(self):
        code, log = self._run([{"date": "2026-12-8", "list": [A, B, GONE]}])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual((log["succeeded"], log["removed"], log["pending_out"]), (2, 1, 0))

        daily = self._files("daily")
        self.assertEqual(len(daily), 1)
        self.assertTrue(daily[0].name.startswith("jlist-20261208-"))
        rows = [json.loads(x) for x in gzip.decompress(daily[0].read_bytes()).decode("utf-8").splitlines()]
        self.assertEqual({r["JID"] for r in rows}, {A, B})
        r = rows[0]
        # Monthly-package field names, so build_parquet.py can read both sources the same way.
        self.assertEqual(r["JFULL"], "主 文\r\n上訴駁回。")
        self.assertEqual((r["change_date"], r["JFULLTYPE"], r["JPDF"]), ("2026-12-08", "text", ""))

        tomb = [json.loads(x) for x in self._files("tombstones")[0].read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(t["jid"], t["source"]) for t in tomb], [(GONE, "jdoc")])
        self.assertEqual(set(tomb[0]), {"jid", "source", "detected_at"})  # no judgment content
        self.assertEqual(json.loads((self.root / "sync/pending/pending.json").read_text()), [])
        sync_log = json.loads(self._files("sync_log")[0].read_text(encoding="utf-8"))
        self.assertEqual(sync_log["status"], "ok")
        self.assertNotIn("上訴駁回", json.dumps(sync_log, ensure_ascii=False))

    def test_deadline_keeps_rest_for_next_night_pending_first(self):
        start = datetime(2026, 12, 15, 5, 49, 57, tzinfo=CST)  # clock passes 05:50 after a few calls
        code, log = self._run([{"date": "2026-12-8", "list": [A, B, GONE]}], start=start)
        self.assertEqual(code, EXIT_INCOMPLETE)
        self.assertTrue(log["stopped_at_deadline"])
        pending = json.loads((self.root / "sync/pending/pending.json").read_text())
        self.assertGreater(len(pending), 0)
        left = {p["jid"] for p in pending}

        order: list[str] = []

        def recording_jdoc(_t, jid):
            order.append(jid)
            return jdoc_ok(jid) if jid != GONE else {"error": "查無資料"}

        code, log = self._run([{"date": "2026-12-9", "list": [OLD]}], jdoc=recording_jdoc,
                              start=datetime(2026, 12, 16, 0, 30, tzinfo=CST))
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(set(order[: len(left)]), left)  # yesterday's leftovers first
        self.assertEqual(order[-1], OLD)
        self.assertEqual(log["pending_in"], len(left))

    def test_jdoc_errors_retried_then_dropped_after_three_nights(self):
        def flaky(_t, jid):
            raise TimeoutError("timeout")

        for night in range(3):
            code, log = self._run([{"date": "2026-12-8", "list": []}] if night else [{"date": "2026-12-8", "list": [A]}],
                                  jdoc=flaky, start=datetime(2026, 12, 15 + night, 0, 30, tzinfo=CST))
            self.assertEqual(code, EXIT_INCOMPLETE)
        self.assertEqual(log["status"], "high_error_rate")
        self.assertEqual(log["errors"], {"exception: TimeoutError": 1})
        self.assertEqual(log["failed_jids"], [A])
        self.assertEqual(json.loads((self.root / "sync/pending/pending.json").read_text()), [])

    def test_scattered_api_errors_do_not_alert(self):
        jids = [f"TPDV,115,訴,{n},20261201,1" for n in range(1, 21)]
        bad = jids[3]

        def jdoc(_t, jid):
            return {"error": "並未將物件參考設定為物件的執行個體。"} if jid == bad else jdoc_ok(jid)

        code, log = self._run([{"date": "2026-12-8", "list": jids}], jdoc=jdoc)
        self.assertEqual((code, log["status"]), (EXIT_OK, "ok_with_errors"))  # 1/20 = 5% <= 10%
        self.assertEqual(log["errors"], {"api: 並未將物件參考設定為物件的執行個體。": 1})
        pending = json.loads((self.root / "sync/pending/pending.json").read_text(encoding="utf-8"))
        self.assertEqual([(p["jid"], p["attempts"]) for p in pending], [(bad, 1)])

    def test_failures_exit_non_zero_and_are_logged(self):
        code, log = run_sync(self.store, auth_fn=lambda: (_ for _ in ()).throw(RuntimeError("驗證失敗")),
                             now_fn=Clock(datetime(2026, 12, 15, 0, 30, tzinfo=CST)), sleep_fn=lambda _s: None)
        self.assertEqual((code, log["status"], len(log["auth_errors"])), (EXIT_API_FAILED, "auth_failed", 3))
        code, log = self._run({"error": "驗證失敗"})
        self.assertEqual((code, log["status"]), (EXIT_API_FAILED, "jlist_failed"))
        code, log = self._run([{"date": "2026-12-8", "list": []}])
        self.assertEqual((code, log["status"]), (EXIT_EMPTY_LIST, "jlist_empty"))
        self.assertEqual(len(self._files("sync_log")), 3)

    def test_outside_service_window_refused(self):
        with self.assertRaises(RuntimeError):
            self._run([], start=datetime(2026, 12, 15, 9, 0, tzinfo=CST))

    def test_jid_index_updated(self):
        (self.root / "jid_index").mkdir()
        (self.root / "jid_index" / "115.txt.gz").write_bytes(encode_gz_jids({GONE, "TPSV,115,台上,9,20260101,1"}))
        code, log = self._run([{"date": "2026-12-8", "list": [A, GONE]}])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(
            parse_gz_jids((self.root / "jid_index" / "115.txt.gz").read_bytes()),
            {A, "TPSV,115,台上,9,20260101,1"},
        )

    def test_limit_for_trial_runs(self):
        # Codex review: a limit at or above the queue length must not report work left.
        for limit, code_expected, attempted, left in ((1, EXIT_INCOMPLETE, 1, 2), (3, EXIT_OK, 3, 0), (10, EXIT_OK, 3, 0)):
            with self.subTest(limit=limit):
                self.tearDown()
                self.setUp()
                code, log = self._run([{"date": "2026-12-8", "list": [A, B, OLD]}], limit=limit)
                self.assertEqual(code, code_expected)
                self.assertEqual((log["queued"], log["attempted"], log["pending_out"]), (3, attempted, left))

    def test_checkpoint_survives_crash(self):
        # 2026-12-15: the first scheduled night wrote nothing; results were only written at the
        # end. Now every `checkpoint_every` results go out as part files with the pending list.
        jids = [f"TPDV,115,訴,{n},20261201,1" for n in range(1, 8)]

        def jdoc(_t, jid):
            if jid == jids[5]:
                raise KeyboardInterrupt  # stands in for the container being killed
            return jdoc_ok(jid)

        with self.assertRaises(KeyboardInterrupt):
            self._run([{"date": "2026-12-8", "list": jids}], jdoc=jdoc, checkpoint_every=2)
        daily = self._files("daily")
        self.assertEqual(len(daily), 2)  # p01 (jids 1-2), p02 (jids 3-4); jid 5 was not saved yet
        saved = {json.loads(line)["JID"] for f in daily for line in gzip.decompress(f.read_bytes()).decode("utf-8").splitlines()}
        self.assertEqual(saved, set(jids[:4]))
        pending = [p["jid"] for p in json.loads((self.root / "sync/pending/pending.json").read_text(encoding="utf-8"))]
        self.assertEqual(pending, jids[4:])  # jid 5 is fetched again next night: no loss

        # A full run with checkpoints writes several parts and the same totals as before.
        self.tearDown()
        self.setUp()
        code, log = self._run([{"date": "2026-12-8", "list": jids + [GONE]}], checkpoint_every=3)
        self.assertEqual(code, EXIT_OK)
        self.assertEqual((log["succeeded"], log["removed"], log["parts"], log["pending_out"]), (7, 1, 3, 0))
        self.assertEqual(len(self._files("daily")), 3)

    def test_error_rate_boundary(self):
        # Exactly 10% does not alert; above 10% does.
        jids = [f"TPDV,115,訴,{n},20261201,1" for n in range(1, 11)]

        def run(bad_count):
            bad = set(jids[:bad_count])
            return self._run([{"date": "2026-12-8", "list": jids}],
                             jdoc=lambda _t, j: {"error": "並未將物件參考設定為物件的執行個體。"} if j in bad else jdoc_ok(j))

        code, log = run(1)
        self.assertEqual((code, log["status"]), (EXIT_OK, "ok_with_errors"))
        self.tearDown()
        self.setUp()
        code, log = run(2)
        self.assertEqual((code, log["status"]), (EXIT_INCOMPLETE, "high_error_rate"))

    def test_write_once_files(self):
        self.store.create("sync/daily", "x.jsonl.gz", b"1")
        with self.assertRaises(FileExistsError):
            self.store.create("sync/daily", "x.jsonl.gz", b"2")


if __name__ == "__main__":
    unittest.main()


class DriveStoreRetryTests(unittest.TestCase):
    """2026-12-15 night: BrokenPipeError on the first upload after hours of JDoc work."""

    def _store(self, fail_plan):
        from unittest.mock import patch

        from daily_sync import DriveStore

        drive = {}  # name -> bytes: what really reached "Drive"
        calls = {"upload": 0, "factory": 0}

        def factory():
            calls["factory"] += 1
            return object()

        def upsert(_svc, _folder, listing, name, content, _mime):
            calls["upload"] += 1
            mode = fail_plan.pop(0) if fail_plan else "ok"
            if mode == "lost_reply":  # written, but the reply never arrived
                drive[name] = content
                raise ConnectionResetError("reset")
            if mode == "broken":
                raise BrokenPipeError(32, "Broken pipe")
            drive[name] = content
            listing[name] = name
            return name

        patches = [
            patch("build_jid_index.ensure_drive_subfolder", lambda _s, parent, part: f"{parent}/{part}"),
            patch("build_jid_index.list_drive_index_files", lambda _s, _f: {n: n for n in drive}),
            patch("build_jid_index.upsert_drive_bytes", upsert),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        store = DriveStore("ROOT", service=object(), service_factory=factory, sleep_fn=lambda _s: None)
        return store, drive, calls

    def test_broken_pipe_reconnects_and_uploads(self):
        store, drive, calls = self._store(["broken"])
        store.create("sync/daily", "a.jsonl.gz", b"x")
        self.assertEqual(drive, {"a.jsonl.gz": b"x"})
        self.assertEqual((calls["upload"], calls["factory"]), (2, 1))

    def test_lost_reply_does_not_duplicate_or_raise(self):
        store, drive, calls = self._store(["lost_reply"])
        store.create("sync/daily", "a.jsonl.gz", b"x")  # must not raise FileExistsError
        self.assertEqual((drive, calls["upload"]), ({"a.jsonl.gz": b"x"}, 1))
        with self.assertRaises(FileExistsError):  # write-once still holds for a real second create
            store.create("sync/daily", "a.jsonl.gz", b"y")

    def test_gives_up_after_retries(self):
        store, drive, _ = self._store(["broken"] * 4)
        with self.assertRaises(BrokenPipeError):
            store.put("sync/pending", "pending.json", b"[]")
        self.assertEqual(drive, {})

