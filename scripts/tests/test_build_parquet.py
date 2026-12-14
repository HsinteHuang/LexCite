import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest.mock import patch

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_parquet import (
    excluded_digest,
    COURT_PREFIX_MAP,
    clean_law_name,
    extract_citation_edges,
    extract_disposition_snippet,
    extract_statute_mentions,
    load_excluded_jids,
    load_manifest,
    parse_archive_package_info,
    parse_jdate,
    resolve_archive_dir,
    resolve_parquet_dir,
    save_manifest,
    scan_archives,
    select_latest_archives,
)

HAS_DUCKDB = importlib.util.find_spec("duckdb") is not None


def _sample(jid: str, title: str = "請求損害賠償", jfull: str | None = None) -> dict:
    parts = jid.split(",")
    return {
        "JID": jid,
        "JYEAR": parts[1],
        "JCASE": parts[2],
        "JNO": parts[3],
        "JDATE": parts[4],
        "JTITLE": title,
        "JFULL": jfull or "主 文\r\n上訴駁回。\r\n理 由\r\n依民法第184條第1項及最高法院112年度台上字第1663號判決。",
        "JPDF": "",
    }


class TestArchiveNames(unittest.TestCase):
    def test_real_opendata_names(self):
        # Names as they exist on the LexCite Google Drive folder (369 files, 2026-12-14).
        info = parse_archive_package_info("199605--(20240315Update).rar")
        self.assertEqual(info["pkg_month"], "199605")
        self.assertEqual(info["pkg_year"], "1996")
        self.assertEqual(info["source_pkg"], "199605_Update20240315")
        self.assertEqual(info["pkg_date"], "2024-03-15")

        info = parse_archive_package_info("202609--(20261116Update).rar")
        self.assertEqual(info["pkg_date"], "2026-11-16")

        plain = parse_archive_package_info("199601.rar")
        self.assertEqual(plain["source_pkg"], "199601")
        self.assertEqual(plain["pkg_date"], "1996-01-31")

        legacy = parse_archive_package_info("202501_Update1.rar")
        self.assertEqual(legacy["source_pkg"], "202501_Update1")

        self.assertIsNone(parse_archive_package_info("202501_Delete-Infor.rar"))
        self.assertIsNone(parse_archive_package_info("202501.rar.part"))
        self.assertIsNone(parse_archive_package_info("202513.rar"))
        self.assertIsNone(parse_archive_package_info("202501--(20249999Update).rar"))

    def test_scan_picks_latest_and_reports_unrecognized(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            for name in (
                "202501.rar",
                "202501--(20250315Update).rar",
                "202501--(20250715Update).rar",
                "202502.rar",
                "202502_Delete-Infor.rar",
                "202503 copy.rar",
                "notes.txt",
            ):
                (d / name).write_bytes(b"x")
            selected, unrecognized = scan_archives(d)
            self.assertEqual(
                [x["source_pkg"] for x in selected], ["202501_Update20250715", "202502"]
            )
            self.assertEqual(unrecognized, ["202503 copy.rar"])
            self.assertEqual(select_latest_archives(d), selected)


class TestHelpers(unittest.TestCase):
    def test_env_var_resolution_priority(self):
        with patch.dict(
            os.environ,
            {
                "LEXCITE_ARCHIVE_DIR": "/tmp/lex_arc",
                "RAR_DIR": "/tmp/rar",
                "LEXCITE_PARQUET_DIR": "/tmp/lex_pq",
                "PARQUET_DIR": "/tmp/pq",
            },
            clear=False,
        ):
            self.assertEqual(resolve_archive_dir(None), pathlib.Path("/tmp/lex_arc"))
            self.assertEqual(resolve_parquet_dir(None), pathlib.Path("/tmp/lex_pq"))

    def test_extractors_and_jdate(self):
        self.assertEqual(parse_jdate("20260902"), "2026-09-02")
        self.assertIsNone(parse_jdate("20269999"))

        jfull = (
            "主 文\r\n"
            "上訴駁回。\r\n"
            "第三審訴訟費用由上訴人負擔。\r\n"
            "理 由\r\n"
            "按最高法院112年度台上字第1663、5249號判決意旨，依民法第184條第1項、第195條規定。"
        )
        self.assertIn("上訴駁回", extract_disposition_snippet(jfull))

        keys = {e[2] for e in extract_citation_edges("TPSV,115,台上,1001,20260902,1", "202609", jfull)}
        self.assertEqual(keys, {"TPSV-112-台上-1663", "TPSV-112-台上-5249"})

        pairs = {(s[2], s[3]) for s in extract_statute_mentions("J", "202609", jfull)}
        self.assertIn(("民法", "第184條第1項"), pairs)
        self.assertIn(("民法", "第195條"), pairs)

    def test_citation_courts(self):
        text = (
            "臺灣高雄地方法院110年度訴字第5號判決、最高行政法院109年度上字第88號判決、"
            "臺灣高雄少年及家事法院111年度家訴字第3號判決、臺北高等行政法院108年度訴字第77號判決可參。"
            "原審112年度上字第9號、本院113年度上字第10號判決。"
        )
        keys = {e[2] for e in extract_citation_edges("J", "P", text)}
        self.assertEqual(
            keys,
            {"KSDV-110-訴-5", "TPAA-109-上-88", "KSYV-111-家訴-3", "TPBA-108-訴-77"},
        )

    def test_civil_and_criminal_keys_do_not_collide(self):
        text = (
            "（最高法院112年度台上字第1663號民事判決、最高法院112年度台上字第1663號刑事判決參照）。"
            "另最高法院110年度台上字第5號判決。"
        )
        edges = {e[2]: e for e in extract_citation_edges("TPSM,115,台上,1,20260101,1", "P", text)}
        self.assertEqual(set(edges), {"TPSV-112-台上-1663", "TPSM-112-台上-1663", "TPSM-110-台上-5"})
        self.assertFalse(edges["TPSV-112-台上-1663"][6])
        self.assertTrue(edges["TPSM-110-台上-5"][6])  # type inferred from the citing criminal judgment

    def test_hard_wrapped_lines(self):
        text = "依民\r\n事訴訟法第78條、最高法院112年度台上\r\n字第1663號判決。"
        self.assertEqual({s[2] for s in extract_statute_mentions("J", "P", text)}, {"民事訴訟法"})
        self.assertEqual({e[2] for e in extract_citation_edges("TPSV,1,台上,1,20260101,1", "P", text)}, {"TPSV-112-台上-1663"})

    def test_chinese_numerals_in_older_judgments(self):
        from build_parquet import to_int

        self.assertEqual([to_int(x) for x in ("1663", "１６６３", "二二四八", "八十二", "十", "一百零五", "二〇")], [1663, 1663, 2248, 82, 10, 105, 20])
        text = "冤獄賠償法第二條第\r\n三款固定有明文。最高法院八十二年度台上字第二二四八號刑事判決、台灣高等法院台南分院八十四年度上訴字第十二號判決。"
        self.assertEqual({(s[2], s[3]) for s in extract_statute_mentions("J", "P", text)}, {("冤獄賠償法", "第2條第3款")})
        keys = {e[2] for e in extract_citation_edges("TPCM,85,台覆,1,19960126", "P", text)}
        self.assertEqual(keys, {"TPSM-82-台上-2248", "TNHM-84-上訴-12"})

    def test_docket_regex_has_no_catastrophic_backtracking(self):
        # 200204 hung for 30+ minutes: a long numeral run after 字第 with no closing 號.
        import time

        text = "最高法院九十年度台上字第" + "一二三四五六七八九〇" * 20 + "、一二三四。" * 50
        start = time.perf_counter()
        self.assertEqual(extract_citation_edges("J", "P", text), [])
        self.assertLess(time.perf_counter() - start, 1.0)
        # A list of dockets still yields one edge each.
        keys = {e[2] for e in extract_citation_edges("TPHM,91,上訴,1,20020403,1", "P", "最高法院九十年度台上字第六八二、六八三號刑事判決")}
        self.assertEqual(keys, {"TPSM-90-台上-682", "TPSM-90-台上-683"})

    def test_article_parts(self):
        rows = extract_statute_mentions("J", "P", "依民法第184條之1第1項第2款、第195條規定。")
        got = {r[3]: r[4:] for r in rows}
        self.assertEqual(got["第184條之1第1項第2款"], (184, 1, 1, 2))
        self.assertEqual(got["第195條"], (195, None, None, None))

    def test_court_codes(self):
        self.assertEqual(COURT_PREFIX_MAP["KSD"], "臺灣高雄地方法院")
        self.assertEqual(COURT_PREFIX_MAP["CTD"], "臺灣橋頭地方法院")
        self.assertEqual(COURT_PREFIX_MAP["TPA"], "最高行政法院")
        self.assertEqual(COURT_PREFIX_MAP["TPB"], "臺北高等行政法院")

    def test_law_name_cleanup(self):
        self.assertEqual(clean_law_name("係犯刑法"), "刑法")
        self.assertEqual(clean_law_name("又依民事訴訟法"), "民事訴訟法")
        self.assertEqual(clean_law_name("違反毒品危害防制條例"), "毒品危害防制條例")
        self.assertEqual(clean_law_name("中華民國刑法"), "刑法")
        self.assertEqual(clean_law_name("兒童及少年福利與權益保障法"), "兒童及少年福利與權益保障法")
        self.assertEqual(clean_law_name("犯罪被害人權益保障法"), "犯罪被害人權益保障法")
        self.assertEqual(clean_law_name("法條全文中華民國刑法"), "刑法")
        self.assertEqual(clean_law_name("本件聲請核與票據法"), "票據法")
        self.assertEqual(clean_law_name("曾犯本條或陸海空軍刑法"), "陸海空軍刑法")
        self.assertEqual(clean_law_name("涉犯刑法"), "刑法")
        self.assertEqual(clean_law_name("無刑法"), "刑法")
        text = "核被告所為係犯刑法第277條第1項之傷害罪。又依民事訴訟法第78條、第85條。適用同法第5條。"
        laws = {s[2] for s in extract_statute_mentions("J", "P", text)}
        self.assertEqual(laws, {"刑法", "民事訴訟法"})

    def test_law_name_map_from_corpus(self):
        from build_parquet import build_law_name_map

        counts = {
            "刑法": 1000, "洗錢防制法": 500, "毒品危害防制條例": 300, "民事訴訟法": 800,
            "犯刑法": 90, "犯洗錢防制法": 60, "犯毒品危害防制條例": 55,
            "符合刑法": 70, "符合洗錢防制法": 52, "符合民事訴訟法": 51,
            "陸海空軍刑法": 120, "修正前洗錢防制法": 80, "本件係就民事訴訟法": 3,
            "不受同法": 200, "條例": 300,
        }
        m = build_law_name_map(counts, min_count=50)
        self.assertEqual(m["犯洗錢防制法"], ("洗錢防制法", None))
        self.assertEqual(m["符合刑法"], ("刑法", None))
        self.assertEqual(m["陸海空軍刑法"], ("陸海空軍刑法", None))
        self.assertEqual(m["修正前洗錢防制法"], ("洗錢防制法", "修正前"))
        self.assertEqual(m["本件係就民事訴訟法"], ("民事訴訟法", None))
        self.assertEqual(m["不受同法"][0], "")
        self.assertEqual(m["條例"][0], "")

    def test_excluded_jids_file_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "tombstones.jsonl").write_text(
                json.dumps({"jid": "TPSV,115,台上,1, 20260101,1", "deleted_date": "2026-12-14"}) + "\n",
                encoding="utf-8",
            )
            (d / "extra.txt").write_text("# removed\nTPDM,114,訴,51,20260416,2\nTPCM,85,台覆,1,19960126\n", encoding="utf-8")
            got = load_excluded_jids(
                [d / "tombstones.jsonl", d / "extra.txt", d / "missing.txt"], optional={d / "missing.txt"}
            )
            self.assertEqual(got, {"TPSV,115,台上,1,20260101,1", "TPDM,114,訴,51,20260416,2", "TPCM,85,台覆,1,19960126"})

    def test_excluded_jids_errors_are_not_silent(self):
        # Review R1: an explicitly named list that is missing, or a malformed line, must fail.
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            with self.assertRaises(FileNotFoundError):
                load_excluded_jids([d / "missing.txt"])
            for bad in ('{"jid": "TPSV,1,台上,1,2026', '{"deleted_date": "2026-12-14"}', "not-a-jid"):
                (d / "bad.jsonl").write_text(bad + "\n", encoding="utf-8")
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    load_excluded_jids([d / "bad.jsonl"])

    def test_single_character_law_names(self):
        # Review R7: "民法第184條" right after punctuation was missed when 2+ chars were required before 法.
        laws = {(s[2], s[3]) for s in extract_statute_mentions("J", "P", "按，民法第184條、刑法第271條定有明文。")}
        self.assertEqual(laws, {("民法", "第184條"), ("刑法", "第271條")})

    def test_manifest_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = pathlib.Path(tmp) / "synced_rar_manifest.json"
            data = {"step1": {"202501": {"filename": "202501.rar", "row_count": 10}}, "step2": {}}
            save_manifest(mpath, data)
            self.assertEqual(load_manifest(mpath)["step1"]["202501"]["row_count"], 10)


@unittest.skipUnless(HAS_DUCKDB, "duckdb not installed")
class TestDuckDBEndToEnd(unittest.TestCase):
    def _zip(self, path: pathlib.Path, files: dict[str, bytes]) -> None:
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in files.items():
                zf.writestr(name, data)

    def test_step1_step2_verify(self):
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, run_step2_month, verify_parquet_store

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            removed = "TPDV,115,訴,9,20260903,1"
            j1 = json.dumps(_sample("TPSV,115,台上,1001,20260902,1"), ensure_ascii=False).encode("utf-8")
            # BOM-prefixed file must be read, not skipped.
            j2 = b"\xef\xbb\xbf" + json.dumps(_sample("TPHV,115,上,7,20260905,1"), ensure_ascii=False).encode("utf-8")
            j3 = json.dumps(_sample(removed), ensure_ascii=False).encode("utf-8")
            self._zip(arc / "202609--(20261116Update).zip", {"a/1.json": j1, "a/2.json": j2, "b/3.json": j3})

            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            pkg = select_latest_archives(arc)[0]
            self.assertTrue(run_step1_month(con, pkg, pq, manifest, excluded_jids={removed}, temp_root=root / "t"))
            info = manifest["step1"]["202609"]
            self.assertEqual((info["json_files"], info["row_count"], info["excluded_removed"]), (3, 2, 1))
            self.assertEqual(info["change_date"], "2026-11-16")

            ft = (pq / "judgments_fulltext/pkg_year=2026/pkg_month=202609/data.parquet").as_posix()
            cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{ft}', hive_partitioning=false)").fetchall()]
            self.assertNotIn("pkg_month", cols)
            self.assertNotIn("_seq", cols)
            self.assertEqual(
                {str(r[0]) for r in con.execute(f"SELECT DISTINCT change_date FROM read_parquet('{ft}')").fetchall()},
                {"2026-11-16"},
            )
            # Unchanged archive is skipped on re-run.
            self.assertFalse(run_step1_month(con, pkg, pq, manifest, excluded_jids={removed}))

            self.assertTrue(run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest, temp_root=root / "t"))
            jp = (pq / "judgments/extractor_version=v1.0.0/pkg_year=2026/pkg_month=202609/data.parquet").as_posix()
            jcols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{jp}', hive_partitioning=false)").fetchall()]
            self.assertNotIn("extractor_version", jcols)

            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest, excluded_jids={removed})
            self.assertEqual(stats["fulltext_rows"], 2)
            self.assertEqual(stats["judgments_rows"], 2)
            self.assertEqual(stats["dup_jids"], 0)
            self.assertEqual(stats["row_count_mismatches"], [])
            self.assertEqual(set(stats["removed_jids_present"].values()), {0})
            self.assertTrue(stats["ok"], stats["problems"])
            self.assertEqual(stats["unknown_court_codes"], [])
            con.close()

    def test_unreadable_json_aborts_month(self):
        import duckdb  # type: ignore
        from build_parquet import run_step1_month

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            good = json.dumps(_sample("TPSV,115,台上,1001,20260902,1"), ensure_ascii=False).encode("utf-8")
            self._zip(
                arc / "202609.zip",
                {"1.json": good, "2.json": b"{broken", "3.json": b'{"JTITLE": "x"}', "4.json": b"null", "5.json": b"[1, 2]"},
            )
            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            pkg = select_latest_archives(arc)[0]
            with self.assertRaises(RuntimeError):
                run_step1_month(con, pkg, pq, manifest)
            self.assertFalse((pq / "judgments_fulltext/pkg_year=2026/pkg_month=202609/data.parquet").exists())
            self.assertTrue(run_step1_month(con, pkg, pq, manifest, allow_errors=True))
            self.assertEqual(manifest["step1"]["202609"]["parse_errors"], 1)
            self.assertEqual(manifest["step1"]["202609"]["missing_jid"], 1)
            self.assertEqual(manifest["step1"]["202609"]["invalid_records"], 3)  # review R5: null and non-object items
            self.assertEqual(manifest["step1"]["202609"]["row_count"], 1)
            con.close()

    def test_removal_list_change_propagates(self):
        # Review R2/R3/R4: adding a JID to the removal list must prune the existing full text,
        # force Step 2 to rebuild, and --verify must check every table and fail on residue.
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, run_step2_month, verify_parquet_store, materialize_latest

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            a, b = "TPSV,115,台上,1001,20260902,1", "TPHV,115,上,7,20260905,1"
            self._zip(
                arc / "202609.zip",
                {"1.json": json.dumps(_sample(a), ensure_ascii=False).encode(), "2.json": json.dumps(_sample(b), ensure_ascii=False).encode()},
            )
            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            pkg = select_latest_archives(arc)[0]
            self.assertTrue(run_step1_month(con, pkg, pq, manifest))
            self.assertTrue(run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest))
            materialize_latest(con, pq, "v1.0.0")
            build1 = manifest["step1"]["202609"]["build_id"]

            # A removal list that does not touch this month only updates the digest:
            # no rewrite, same build_id, so Step 2 is not redone.
            mtime = (pq / "judgments_fulltext" / "pkg_year=2026" / "pkg_month=202609" / "data.parquet").stat().st_mtime_ns
            self.assertTrue(run_step1_month(con, pkg, pq, manifest, excluded_jids={"KSDV,115,訴,1,20261201,1"}))
            self.assertEqual(manifest["step1"]["202609"]["build_id"], build1)
            self.assertEqual((pq / "judgments_fulltext" / "pkg_year=2026" / "pkg_month=202609" / "data.parquet").stat().st_mtime_ns, mtime)
            self.assertFalse(run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest))

            # Removal list changes: verify now fails on derived + analysis residue.
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest, excluded_jids={b})
            self.assertFalse(stats["ok"])
            self.assertEqual(stats["removed_jids_present"]["judgments_fulltext"], 1)
            self.assertEqual(stats["removed_jids_present"]["judgments"], 1)
            self.assertEqual(stats["removed_jids_present"]["analysis/extractor_version=v1.0.0/judgments_latest.parquet"], 1)

            # Step 1 prunes without re-extracting; Step 2 sees the new build_id and rebuilds.
            self.assertTrue(run_step1_month(con, pkg, pq, manifest, excluded_jids={b}))
            self.assertNotEqual(manifest["step1"]["202609"]["build_id"], build1)
            self.assertEqual(manifest["step1"]["202609"]["row_count"], 1)
            self.assertFalse(run_step1_month(con, pkg, pq, manifest, excluded_jids={b}))
            stale = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest, excluded_jids={b})
            self.assertEqual(stale["months_stale_step2"], ["202609"])
            self.assertTrue(run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest))
            materialize_latest(con, pq, "v1.0.0")
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest, excluded_jids={b})
            self.assertTrue(stats["ok"], stats["problems"])
            self.assertEqual(set(stats["removed_jids_present"].values()), {0})
            con.close()

    def test_court_codes_from_headers(self):
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, build_court_codes

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            files = {}
            for i in range(25):  # PCE: header names the branch -> full name derived
                jid = f"PCEV,115,板小,{i + 1},20260901,1"
                head = "臺灣新北地方法院板橋簡易庭小額民事判決\r\n" if i % 2 else "台灣新北地方法院簡易庭\r\n板橋簡易庭民事判決\r\n"
                files[f"p{i}.json"] = json.dumps(_sample(jid, jfull=head + "主 文"), ensure_ascii=False).encode()
            for i in range(3):  # XYZ: too little evidence -> stays NULL
                jid = f"XYZV,115,訴,{i + 1},20260901,1"
                files[f"x{i}.json"] = json.dumps(_sample(jid, jfull="臺灣某某地方法院民事判決\r\n"), ensure_ascii=False).encode()
            self._zip(arc / "202609.zip", files)
            con = duckdb.connect(":memory:")
            run_step1_month(con, select_latest_archives(arc)[0], pq, {"step1": {}})
            status = build_court_codes(con, pq)
            rows = {
                r[0]: r[1:]
                for r in con.execute(
                    f"SELECT court_code, court_name, status, court_evidence, branch_evidence "
                    f"FROM read_csv('{(pq / 'analysis' / 'court_codes.csv').as_posix()}')"
                ).fetchall()
            }
            self.assertEqual(rows["PCE"][:2], ("臺灣新北地方法院板橋簡易庭", "derived"))
            self.assertEqual(rows["PCE"][2:], (25, 25))
            self.assertEqual(rows["XYZ"][:2], (None, "insufficient_evidence"))
            self.assertEqual(status, {"derived": 1, "insufficient_evidence": 1})
            con.close()

    def test_max_hours_stops_and_resumes(self):
        import build_parquet

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            for month in ("202608", "202609"):
                jid = f"TPSV,115,台上,{month[-1]},{month}01,1"
                self._zip(arc / f"{month}.zip", {"1.json": json.dumps(_sample(jid), ensure_ascii=False).encode()})
            base = ["build_parquet.py", "--archive-dir", str(arc), "--parquet-dir", str(pq)]
            with patch.object(sys, "argv", base + ["--max-hours", "0.0000001"]):
                self.assertEqual(build_parquet.main(), 3)
            with patch.object(sys, "argv", base + ["--max-hours", "6", "--materialize-latest", "--verify"]):
                self.assertEqual(build_parquet.main(), 0)
            manifest = json.loads((pq / "synced_rar_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(manifest["step1"]), ["202608", "202609"])
            self.assertEqual(sorted(manifest["step2"]["v1.0.0"]), ["202608", "202609"])

    def test_verify_fails_without_step2_or_with_invalid_records(self):
        # Codex review: a store with full text but no derived tables must not pass --verify,
        # and records skipped under --allow-errors must count as data loss.
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, run_step2_month, verify_parquet_store

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            good = json.dumps(_sample("TPSV,115,台上,1,20260901,1"), ensure_ascii=False).encode()
            self._zip(arc / "202609.zip", {"1.json": good, "2.json": b"[1]"})
            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            run_step1_month(con, select_latest_archives(arc)[0], pq, manifest, allow_errors=True)

            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertFalse(stats["ok"])
            self.assertEqual(stats["months_missing_step2"], ["202609"])
            self.assertEqual(stats["invalid_records_total"], 1)

            run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest)
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertEqual(stats["months_missing_step2"], [])
            self.assertFalse(stats["ok"])  # the invalid record is still reported as data loss
            self.assertIn("JSON read errors recorded in manifest (built with --allow-errors)", stats["problems"])

            # A derived file deleted after the fact is caught too.
            (pq / "citation_edges" / "extractor_version=v1.0.0" / "pkg_year=2026" / "pkg_month=202609" / "data.parquet").unlink()
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertEqual(stats["months_missing_step2"], ["202609"])
            con.close()

    def _daily(self, path: pathlib.Path, rows: list[dict]) -> None:
        import gzip

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")))

    def test_nightly_sync_files_merged(self):
        # Item 17-2: daily_sync.py output -> daily-*.parquet next to the monthly files.
        import build_parquet

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq, sync = root / "archives", root / "parquet", root / "archives" / "sync"
            arc.mkdir()
            pq.mkdir()
            old, gone, new = "TPSV,115,台上,1,20260902,1", "TPHV,115,上,7,20260905,1", "TPDV,115,訴,9,20261201,1"
            self._zip(arc / "202609.zip", {f"{i}.json": json.dumps(_sample(j), ensure_ascii=False).encode() for i, j in enumerate((old, gone))})

            def nightly(jid, text, date="2026-12-08"):
                rec = _sample(jid, jfull=text)
                rec.update({"JFULLTYPE": "text", "ATTACHMENTS": [], "change_date": date, "fetched_at": "2026-12-15T00:40:00+08:00"})
                return rec

            # The nightly file re-delivers `old` (changed later than the package) and a new judgment.
            self._daily(sync / "daily" / "jlist-20261208-r1.jsonl.gz",
                        [nightly(old, "主 文\r\n更正後內容。依民法第184條。"), nightly(new, "主 文\r\n駁回。")])
            base = ["build_parquet.py", "--archive-dir", str(arc), "--parquet-dir", str(pq)]
            with patch.object(sys, "argv", base + ["--materialize-latest", "--verify"]):
                self.assertEqual(build_parquet.main(), 0)
            daily_ft = pq / "judgments_fulltext" / "pkg_year=2026" / "pkg_month=202612" / "daily-jlist-20261208-r1.parquet"
            self.assertTrue(daily_ft.is_file())
            for table in ("judgments", "citation_edges", "statute_mentions"):
                self.assertTrue((pq / table / "extractor_version=v1.0.0" / "pkg_year=2026" / "pkg_month=202612" / "daily-jlist-20261208-r1.parquet").is_file())

            import duckdb  # type: ignore
            latest = pq / "analysis" / "extractor_version=v1.0.0" / "judgments_latest.parquet"
            rows = dict(duckdb.sql(f"SELECT jid, source_pkg FROM read_parquet('{latest.as_posix()}')").fetchall())
            self.assertEqual(rows, {old: "jlist-20261208-r1", gone: "202609", new: "jlist-20261208-r1"})
            manifest = json.loads((pq / "synced_rar_manifest.json").read_text(encoding="utf-8"))
            info = manifest["daily"]["jlist-20261208-r1.jsonl.gz"]
            self.assertEqual((info["row_count"], info["months"]), (2, ["202612"]))

            # A tombstone from the nightly check removes the JID everywhere, daily files included.
            (sync / "tombstones").mkdir()
            (sync / "tombstones" / "20261216-r2.jsonl").write_text(
                json.dumps({"jid": new, "source": "jdoc", "detected_at": "2026-12-16T00:50:00+08:00"}) + "\n", encoding="utf-8")
            (sync / "tombstones" / "20261216-r3.jsonl").write_text(
                json.dumps({"jid": gone, "source": "jdoc", "detected_at": "2026-12-16T00:51:00+08:00"}) + "\n", encoding="utf-8")
            with patch.object(sys, "argv", base + ["--materialize-latest", "--verify"]):
                self.assertEqual(build_parquet.main(), 0)
            rows = dict(duckdb.sql(f"SELECT jid, source_pkg FROM read_parquet('{latest.as_posix()}')").fetchall())
            self.assertEqual(rows, {old: "jlist-20261208-r1"})

            # Re-run: nothing to do.
            out = io.StringIO()
            with patch.object(sys, "argv", base), redirect_stdout(out):
                self.assertEqual(build_parquet.main(), 0)
            self.assertIn("Nightly sync files merged: 0", out.getvalue())

            # A corrupt line stops the merge unless --allow-errors.
            self._daily(sync / "daily" / "jlist-20261209-r4.jsonl.gz", [{"JID": "bad"}])
            with patch.object(sys, "argv", base + ["--step", "daily"]), self.assertRaises(RuntimeError):
                build_parquet.main()

    def test_prune_interrupted_after_swap_still_rebuilds_derived(self):
        # Codex review: crash after the pruned file replaced data.parquet but before the final
        # manifest save. Re-reading the manifest from disk and re-running must still rebuild
        # Step 2 so no derived or analysis table keeps the removed JID.
        import duckdb  # type: ignore
        from build_parquet import load_manifest, materialize_latest, run_step1_month, run_step2_month, save_manifest, verify_parquet_store

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc, pq = root / "archives", root / "parquet"
            arc.mkdir()
            pq.mkdir()
            a, b = "TPSV,115,台上,1001,20260902,1", "TPHV,115,上,7,20260905,1"
            self._zip(arc / "202609.zip", {f"{i}.json": json.dumps(_sample(j), ensure_ascii=False).encode() for i, j in enumerate((a, b))})
            mp = pq / "synced_rar_manifest.json"
            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            pkg = select_latest_archives(arc)[0]
            run_step1_month(con, pkg, pq, manifest, manifest_path=mp)
            run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest)
            save_manifest(mp, manifest)

            run_step1_month(con, pkg, pq, manifest, excluded_jids={b}, manifest_path=mp)  # prunes, then "crashes"
            manifest = load_manifest(mp)  # only what reached disk before the crash
            self.assertNotEqual(manifest["step1"]["202609"].get("excluded_digest"), excluded_digest({b}))

            run_step1_month(con, pkg, pq, manifest, excluded_jids={b}, manifest_path=mp)
            self.assertTrue(run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest))
            materialize_latest(con, pq, "v1.0.0")
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest, excluded_jids={b})
            self.assertTrue(stats["ok"], stats["problems"])
            self.assertEqual(set(stats["removed_jids_present"].values()), {0})
            con.close()

    def test_daily_source_spanning_two_months(self):
        # Codex review: one source file in two partitions must count both; a missing derived
        # file in either month must fail --verify.
        import build_parquet

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            pq, sync = root / "parquet", root / "sync"
            pq.mkdir()
            rows = []
            for jid, date in (("TPDV,115,訴,1,20261130,1", "2026-11-30"), ("TPDV,115,訴,2,20261201,1", "2026-12-01")):
                rec = _sample(jid)
                rec.update({"change_date": date, "fetched_at": "2026-12-15T00:40:00+08:00"})
                rows.append(rec)
            self._daily(sync / "daily" / "jlist-x-r1.jsonl.gz", rows)
            base = ["build_parquet.py", "--parquet-dir", str(pq), "--sync-dir", str(sync)]
            with patch.object(sys, "argv", base + ["--step", "daily"]):
                self.assertEqual(build_parquet.main(), 0)
            import duckdb  # type: ignore

            con = duckdb.connect(":memory:")
            manifest = json.loads((pq / "synced_rar_manifest.json").read_text(encoding="utf-8"))
            stats = build_parquet.verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertEqual(stats["daily_fulltext_rows"], 2)
            self.assertEqual(stats["row_count_mismatches"], [])
            self.assertEqual(stats["daily_missing_derived"], [])
            (pq / "citation_edges" / "extractor_version=v1.0.0" / "pkg_year=2026" / "pkg_month=202611" / "daily-jlist-x-r1.parquet").unlink()
            stats = build_parquet.verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertEqual(stats["daily_missing_derived"], ["jlist-x-r1.jsonl.gz"])
            self.assertFalse(stats["ok"])
            con.close()

    def test_latest_version_follows_package_date(self):
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, run_step2_month, verify_parquet_store

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc_a, arc_b, pq = root / "a", root / "b", root / "parquet"
            for d in (arc_a, arc_b, pq):
                d.mkdir()
            jid = "TPSV,115,台上,1001,20260902,1"
            # Same judgment appears in two monthly packages; the later Update must win
            # even if it is converted first.
            self._zip(arc_b / "202610--(20261215Update).zip", {"1.json": json.dumps(_sample(jid, "新版"), ensure_ascii=False).encode()})
            self._zip(arc_a / "202609--(20261116Update).zip", {"1.json": json.dumps(_sample(jid, "舊版"), ensure_ascii=False).encode()})
            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            run_step1_month(con, select_latest_archives(arc_b)[0], pq, manifest)
            run_step1_month(con, select_latest_archives(arc_a)[0], pq, manifest)
            run_step2_month(con, "2026", "202609", pq, "v1.0.0", manifest)
            run_step2_month(con, "2026", "202610", pq, "v1.0.0", manifest)
            stats = verify_parquet_store(con, pq, "v1.0.0", manifest=manifest)
            self.assertEqual((stats["dup_jids"], stats["judgments_latest_rows"]), (1, 1))
            self.assertEqual(con.execute("SELECT jtitle FROM judgments_latest").fetchone()[0], "新版")

            from build_parquet import materialize_latest

            counts = materialize_latest(con, pq, "v1.0.0")
            counts.pop("court_codes")
            self.assertEqual(counts, {"judgments_latest": 1, "citation_edges_latest": 1, "statute_mentions_latest": 1})
            lp = (pq / "analysis/extractor_version=v1.0.0/judgments_latest.parquet").as_posix()
            self.assertEqual(con.execute(f"SELECT jtitle FROM read_parquet('{lp}')").fetchone()[0], "新版")
            con.close()


if __name__ == "__main__":
    unittest.main()
