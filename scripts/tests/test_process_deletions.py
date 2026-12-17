import gzip
import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

from datetime import datetime
from unittest.mock import patch

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from process_deletions import (
    CST,
    REDACTED_SUMMARY_NOTICE,
    DeletionRecord,
    apply_deletion_records,
    check_cases_via_jdoc,
    collect_site_jids,
    detect_jdoc_removal,
    find_site_hits,
    parse_delete_infor_file,
    parse_delete_infor_text,
    redact_citation_references,
    remove_case_page_and_screenshots,
    summary_line,
)


class TestProcessDeletions(unittest.TestCase):
    def test_jdoc_not_found_detection_and_check_cases_no_autodelete(self):
        removed, reason = detect_jdoc_removal(
            {"error": "查無資料，本裁判可能未公開或已從系統移除，請確認後再試。"}
        )
        self.assertTrue(removed)
        self.assertIn("查無資料", reason)

        ok_removed, _ = detect_jdoc_removal({"JID": "TPSV,113,台上,1624,20250507,1", "JFULLX": {}})
        self.assertFalse(ok_removed)

        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            cases_dir = root / "cases"
            cases_dir.mkdir()
            case_file = cases_dir / "TPDM-114-訴-51-20260416-2.json"
            case_file.write_text(
                json.dumps(
                    {
                        "slug": "TPDM-114-訴-51-20260416-2",
                        "fjudId": "TPDM,114,訴,51,20260416,2",
                        "citations": [
                            {
                                "id": "TPSM-110-台上-183",
                                "fjudId": "TPSM,110,台上,183,20211215,1",
                                "fjudUrl": "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSM%2c110%2c%e5%8f%b0%e4%b8%8a%2c183%2c20211215%2c1",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            def fake_auth():
                return "FAKE_TOKEN"

            def fake_jdoc(_token, jid):
                if jid == "TPSM,110,台上,183,20211215,1":
                    return {"error": "查無資料，本裁判可能未公開或已從系統移除"}
                return {"JID": jid, "JFULLX": {"JFULLCONTENT": "ok"}}

            report = check_cases_via_jdoc(
                cases_dir, auth_fn=fake_auth, jdoc_fn=fake_jdoc, force=True, throttle_seconds=0.0
            )
            self.assertEqual(report["total"], 2)
            self.assertEqual(report["public_count"], 1)
            self.assertEqual(report["removed_count"], 1)
            self.assertEqual(report["removed"][0]["jid"], "TPSM,110,台上,183,20211215,1")
            # Must NOT auto-delete any file
            self.assertTrue(case_file.is_file())

    def test_parse_delete_infor_formats(self):
        txt = (
            "# comment\n"
            "TPSV,113,台上,1624,20250507,1\n"
            "tpdm,114,訴,51,20260416,2,2026-12-10,不公開\n"
        )
        recs = parse_delete_infor_text(txt, detected_date="2026-12-13")
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0].jid, "TPSV,113,台上,1624,20250507,1")
        self.assertEqual(recs[1].jid, "TPDM,114,訴,51,20260416,2")
        self.assertEqual(recs[0].source, "delete_infor")

        js = json.dumps({"list": [{"JID": "TPHV,111,上,316,20230711,1", "DELETE_DATE": "2026-12-12"}]})
        recs_js = parse_delete_infor_text(js)
        self.assertEqual(len(recs_js), 1)
        self.assertEqual(recs_js[0].jid, "TPHV,111,上,316,20230711,1")
        self.assertEqual(recs_js[0].detected_date, "2026-12-12")

        with tempfile.TemporaryDirectory() as tmp:
            zpath = pathlib.Path(tmp) / "202610_Delete-Infor.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("delete_list.txt", "ULDM,113,訴,564,20250206,1\n")
            recs_zip = parse_delete_infor_file(zpath, detected_date="2026-12-13")
            self.assertEqual(len(recs_zip), 1)
            self.assertEqual(recs_zip[0].jid, "ULDM,113,訴,564,20250206,1")

    def test_apply_deletions_dry_run_and_execute(self):
        target_jid = "TPDM,113,國審訴,1,20250513,9"
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            cases_dir = root / "cases"
            shots_dir = root / "screenshots"
            index_dir = root / "jid_index"
            data_dir = root / "data"
            log_path = root / "deletion_log.jsonl"
            for d in (cases_dir, shots_dir, index_dir, data_dir):
                d.mkdir()

            # 1. Target case page & screenshots
            target_slug = "TPDM-113-國審訴-1-20250513-9"
            target_case = cases_dir / f"{target_slug}.json"
            target_case.write_text(
                json.dumps({"slug": target_slug, "fjudId": target_jid, "title": "秘密案件"}, ensure_ascii=False),
                encoding="utf-8",
            )
            target_shot_dir = shots_dir / target_slug
            target_shot_dir.mkdir()
            (target_shot_dir / "p1.png").write_bytes(b"png")

            # 2. Citing case referencing target_jid
            citing_case = cases_dir / "TPDM-114-訴-51-20260416-2.json"
            citing_case.write_text(
                json.dumps(
                    {
                        "slug": "TPDM-114-訴-51-20260416-2",
                        "fjudId": "TPDM,114,訴,51,20260416,2",
                        "citations": [
                            {
                                "id": "TPDM-113-國審訴-1",
                                "fjudId": target_jid,
                                "localSlug": target_slug,
                                "caseNumber": "臺灣臺北地方法院 113 年度國審訴字第 1 號",
                                "court": "臺灣臺北地方法院",
                                "caseCategory": "刑事判決",
                                "rocDate": "民國 114 年 05 月 13 日",
                                "primaryStance": "aligned",
                                "summary": "被告涉犯過失致死罪之原文摘錄……",
                                "omittedText": "某段省略文字",
                                "sourceLocation": "理由欄第3段",
                                "fjudUrl": "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPDM%2c113%2c%e5%9c%8b%e5%af%a9%e8%a8%b4%2c1%2c20250513%2c9",
                                "fjudPdfUrl": "https://example.com/test.pdf",
                                "occurrences": [{"section": "理由", "excerpt": "本院引用前開字號。", "stance": "aligned"}],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            # 3. jid_index shard & manifest
            with gzip.open(index_dir / "113.txt.gz", "wt", encoding="utf-8") as f:
                f.write(f"{target_jid}\nTPDM,113,訴,2,20250101,1\n")
            (index_dir / "manifest.json").write_text(
                json.dumps({"years": {"113": {"count": 2}}}, ensure_ascii=False),
                encoding="utf-8",
            )

            # 4. Cached raw judgment file
            raw_file = data_dir / f"{target_jid}.json"
            raw_file.write_text('{"JFULL": "秘密全文"}', encoding="utf-8")

            rec = DeletionRecord(jid=target_jid, source="jdoc_not_found", detected_date="2026-12-13")

            # Dry-run first: must NOT modify anything
            dry_res = apply_deletion_records(
                [rec], cases_dir, shots_dir, index_dir=index_dir, data_dir=data_dir, log_path=log_path, apply=False
            )
            self.assertFalse(dry_res[0]["applied"])
            self.assertTrue(target_case.is_file())
            self.assertTrue(target_shot_dir.is_dir())
            self.assertFalse(log_path.exists())

            # Execute with apply=True
            res = apply_deletion_records(
                [rec], cases_dir, shots_dir, index_dir=index_dir, data_dir=data_dir, log_path=log_path, apply=True
            )
            self.assertTrue(res[0]["applied"])
            self.assertFalse(target_case.exists())
            self.assertFalse(target_shot_dir.exists())
            self.assertFalse(raw_file.exists())

            # Citing case preserved docket info, redacted links & transcribed summary
            citing_data = json.loads(citing_case.read_text(encoding="utf-8"))
            cit = citing_data["citations"][0]
            self.assertEqual(cit["caseNumber"], "臺灣臺北地方法院 113 年度國審訴字第 1 號")
            self.assertEqual(cit["fjudUrl"], "")
            self.assertIsNone(cit["fjudPdfUrl"])
            self.assertNotIn("localSlug", cit)
            self.assertIsNone(cit["omittedText"])
            self.assertEqual(cit["sourceLocation"], "")
            self.assertEqual(cit["summary"], REDACTED_SUMMARY_NOTICE)

            # jid_index updated
            with gzip.open(index_dir / "113.txt.gz", "rt", encoding="utf-8") as f:
                remaining = f.read().splitlines()
            self.assertEqual(remaining, ["TPDM,113,訴,2,20250101,1"])
            manifest = json.loads((index_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["years"]["113"]["count"], 1)

            # deletion_log has NO judgment content
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn(target_jid, log_text)
            self.assertNotIn("秘密", log_text)
            self.assertNotIn("過失致死", log_text)

    def test_collect_site_jids_from_repo(self):
        repo_cases = SCRIPTS_DIR.parent / "src" / "data" / "cases"
        items = collect_site_jids(repo_cases)
        case_items = [x for x in items if x["role"] == "case"]
        # One per case file, so adding a case does not break the test.
        self.assertEqual(len(case_items), len(list(repo_cases.glob("*.json"))))
        self.assertGreater(len(items), 30)

    def test_d1_url_jid_matching_and_repo_34_citations(self):
        target_jid = "TYDM,114,審金訴,1411,20250627,1"
        url_variants = [
            "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TYDM%2c114%2c%e5%af%a9%e9%87%91%e8%a8%b4%2c1411%2c20250627%2c1",
            "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TYDM%2C114%2C%E5%AF%A9%E9%87%91%E8%A8%B4%2C1411%2C20250627%2C1",
            "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TYDM,114,審金訴,1411,20250627,1",
        ]
        for idx, url in enumerate(url_variants):
            with tempfile.TemporaryDirectory() as tmp:
                cases_dir = pathlib.Path(tmp) / "cases"
                shots_dir = pathlib.Path(tmp) / "screenshots"
                cases_dir.mkdir()
                shots_dir.mkdir()
                # Citing case WITHOUT fjudId on citation, only fjudUrl
                (cases_dir / f"citing_{idx}.json").write_text(
                    json.dumps(
                        {
                            "slug": f"citing_{idx}",
                            "fjudId": "TPHV,114,重上,286,20261103,1",
                            "citations": [
                                {
                                    "id": "TYDM-114-審金訴-1411",
                                    "caseNumber": "臺灣桃園地方法院 114 年度審金訴字第 1411 號",
                                    "summary": "應移除之摘錄",
                                    "fjudUrl": url,
                                    "fjudPdfUrl": None,
                                }
                            ],
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                # Case page itself WITHOUT fjudId, only fjudUrl
                (cases_dir / f"self_{idx}.json").write_text(
                    json.dumps({"slug": f"self_{idx}", "fjudUrl": url}, ensure_ascii=False),
                    encoding="utf-8",
                )
                acts_red = redact_citation_references(target_jid, cases_dir, apply=False)
                self.assertEqual(acts_red, [f"would_redact_citations_in:citing_{idx}.json"])
                acts_del = remove_case_page_and_screenshots(target_jid, cases_dir, shots_dir, apply=False)
                self.assertEqual(acts_del, [f"would_delete_case:self_{idx}.json"])

        # Dry-run across all cited JIDs in repo's src/data/cases/
        repo_cases = SCRIPTS_DIR.parent / "src" / "data" / "cases"
        cited_jids = [x["jid"] for x in collect_site_jids(repo_cases) if x["role"] == "citation"]
        self.assertGreaterEqual(len(cited_jids), 34)
        matched = 0
        for cjid in cited_jids:
            if redact_citation_references(cjid, repo_cases, apply=False):
                matched += 1
        self.assertEqual(matched, len(cited_jids))

    def test_d3_service_window_and_throttling(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_dir = pathlib.Path(tmp) / "cases"
            cases_dir.mkdir()
            (cases_dir / "a.json").write_text(
                json.dumps(
                    {
                        "slug": "a",
                        "fjudId": "TPDM,114,訴,51,20260416,2",
                        "citations": [{"id": "c1", "fjudId": "TPSM,110,台上,183,20211215,1"}],
                    }
                ),
                encoding="utf-8",
            )
            outside = datetime(2026, 12, 13, 14, 0, tzinfo=CST)
            inside = datetime(2026, 12, 13, 2, 30, tzinfo=CST)

            with self.assertRaises(RuntimeError):
                check_cases_via_jdoc(
                    cases_dir,
                    auth_fn=lambda: "T",
                    jdoc_fn=lambda _t, j: {"JID": j},
                    now_cst=outside,
                    force=False,
                    throttle_seconds=0.0,
                )

            with patch("process_deletions.time.sleep") as mock_sleep:
                rep = check_cases_via_jdoc(
                    cases_dir,
                    auth_fn=lambda: "T",
                    jdoc_fn=lambda _t, j: {"JID": j},
                    now_cst=inside,
                    force=False,
                    throttle_seconds=0.5,
                )
            self.assertEqual(rep["public_count"], 2)
            mock_sleep.assert_called_once_with(0.5)

    def test_jdoc_skips_pre1996_and_family_court_jids(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases_dir = pathlib.Path(tmp) / "cases"
            cases_dir.mkdir()
            (cases_dir / "a.json").write_text(
                json.dumps(
                    {
                        "slug": "a",
                        "fjudId": "TPDM,114,訴,51,20260416,2",
                        "citations": [
                            {"id": "c_old", "fjudId": "TPSM,76,台上,4986,19870730,1"},
                            {"id": "c_fam", "fjudId": "TPHU,111,家上更一,16,20230118,1"},
                            {"id": "c_ok", "fjudId": "TPSM,110,台上,183,20211215,1"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            called: list[str] = []

            def fake_jdoc(_t, j):
                called.append(j)
                return {"JID": j}

            rep = check_cases_via_jdoc(
                cases_dir,
                auth_fn=lambda: "T",
                jdoc_fn=fake_jdoc,
                force=True,
                throttle_seconds=0.0,
            )
            self.assertEqual(rep["total"], 4)
            self.assertEqual(rep["public_count"], 2)
            self.assertEqual(rep["removed_count"], 0)
            self.assertEqual(rep["error_count"], 0)
            self.assertEqual(rep["unchecked_count"], 2)
            self.assertEqual({x["status"] for x in rep["unchecked"]}, {"unchecked"})
            self.assertEqual(
                {x["reason"] for x in rep["unchecked"]},
                {"pre_1996_not_in_jdoc", "family_court_unsupported_by_jdoc"},
            )
            self.assertEqual(summary_line(rep), "SUMMARY total=4 public=2 removed=0 error=0 unchecked=2")
            self.assertEqual(
                set(called),
                {"TPDM,114,訴,51,20260416,2", "TPSM,110,台上,183,20211215,1"},
            )

    def test_delete_infor_hits_family_and_pre1996_site_jids(self):
        # Item 16-1: JDoc cannot check these JIDs, so Delete-Infor matching must catch them.
        with tempfile.TemporaryDirectory() as tmp:
            cases_dir = pathlib.Path(tmp) / "cases"
            shots = pathlib.Path(tmp) / "shots"
            cases_dir.mkdir()
            fam, old = "TPHU,111,家上更一,16,20230118,1", "TPSM,76,台上,4986,19870730,1"
            (cases_dir / "a.json").write_text(
                json.dumps(
                    {
                        "slug": "a",
                        "fjudId": "TPDM,114,訴,51,20260416,2",
                        "citations": [
                            {"id": "c_fam", "fjudId": fam, "summary": "x"},
                            {"id": "c_old", "fjudId": old, "summary": "y"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            records = parse_delete_infor_text(f"{fam}\nTPDV,113,訴,1,20240101,1\n{old}\n", detected_date="2026-12-14")
            hits = find_site_hits(records, cases_dir)
            self.assertEqual({h["jid"] for h in hits}, {fam, old})
            self.assertEqual({h["role"] for h in hits}, {"citation"})
            results = apply_deletion_records(records, cases_dir, shots, apply=False)
            fam_actions = next(r["actions"] for r in results if r["jid"] == fam)
            self.assertIn("would_redact_citations_in:a.json", fam_actions)


if __name__ == "__main__":
    unittest.main()
