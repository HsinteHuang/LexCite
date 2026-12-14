import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from build_parquet import (
    extract_citation_edges,
    extract_disposition_snippet,
    extract_statute_mentions,
    load_manifest,
    parse_archive_package_info,
    parse_jdate,
    resolve_archive_dir,
    resolve_parquet_dir,
    save_manifest,
    select_latest_archives,
)

HAS_DUCKDB = importlib.util.find_spec("duckdb") is not None


class TestBuildParquet(unittest.TestCase):
    def test_parse_archive_package_info_and_select_latest(self):
        self.assertEqual(parse_archive_package_info("202501.rar"), ("2025", "202501", "202501", 0))
        self.assertEqual(
            parse_archive_package_info("202501_Update1.rar"),
            ("2025", "202501", "202501_Update1", 1),
        )
        self.assertIsNone(parse_archive_package_info("202501_Delete-Infor.rar"))
        self.assertIsNone(parse_archive_package_info("202501.rar.part"))

        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp)
            (d / "202501.rar").write_bytes(b"old")
            (d / "202501_Update1.rar").write_bytes(b"new")
            (d / "202502.rar").write_bytes(b"feb")
            (d / "202502_Delete-Infor.rar").write_bytes(b"del")
            selected = select_latest_archives(d)
            self.assertEqual([x["source_pkg"] for x in selected], ["202501_Update1", "202502"])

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
        disp = extract_disposition_snippet(jfull)
        self.assertIn("上訴駁回", disp)

        edges = extract_citation_edges("TPSV,115,台上,1001,20260902,1", "202609", jfull)
        keys = {e[2] for e in edges}
        self.assertEqual(keys, {"TPS-112-台上-1663", "TPS-112-台上-5249"})

        statutes = extract_statute_mentions("TPSV,115,台上,1001,20260902,1", "202609", jfull)
        pairs = {(s[2], s[3]) for s in statutes}
        self.assertIn(("民法", "第184條第1項"), pairs)
        self.assertIn(("民法", "第195條"), pairs)

    def test_manifest_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = pathlib.Path(tmp) / "synced_rar_manifest.json"
            data = {"step1": {"202501": {"filename": "202501.rar", "row_count": 10}}, "step2": {}}
            save_manifest(mpath, data)
            loaded = load_manifest(mpath)
            self.assertEqual(loaded["step1"]["202501"]["row_count"], 10)

    @unittest.skipUnless(HAS_DUCKDB, "duckdb not installed")
    def test_end_to_end_duckdb_step1_step2_and_verify(self):
        import duckdb  # type: ignore
        from build_parquet import run_step1_month, run_step2_month, verify_parquet_store

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            arc_dir = root / "archives"
            pq_dir = root / "parquet"
            arc_dir.mkdir()
            pq_dir.mkdir()

            zpath = arc_dir / "202609.zip"
            sample_json = {
                "JID": "TPSV,115,台上,1001,20260902,1",
                "JYEAR": "115",
                "JCASE": "台上",
                "JNO": "1001",
                "JDATE": "20260902",
                "JTITLE": "請求損害賠償",
                "JFULL": "主 文\r\n上訴駁回。\r\n理 由\r\n依民法第184條第1項及最高法院112年度台上字第1663號判決。",
                "JPDF": "",
            }
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("TPSV,115,台上,1001,20260902,1.json", json.dumps(sample_json, ensure_ascii=False))

            con = duckdb.connect(":memory:")
            manifest = {"step1": {}, "step2": {}}
            pkg = select_latest_archives(arc_dir)[0]
            self.assertTrue(run_step1_month(con, pkg, pq_dir, manifest))
            self.assertTrue(run_step2_month(con, "2026", "202609", pq_dir, "v1.0.0", manifest))
            stats = verify_parquet_store(con, pq_dir, "v1.0.0")
            self.assertEqual(stats["fulltext_rows"], 1)
            self.assertEqual(stats["judgments_rows"], 1)
            self.assertEqual(stats["dup_jids"], 0)
            con.close()


if __name__ == "__main__":
    unittest.main()
