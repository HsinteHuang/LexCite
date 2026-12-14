#!/usr/bin/env python3
"""
LexCite Removal & Non-Disclosure Compliance Processor (Item 16).

Implements Daily_Sync_Design.md Section 5 and Judicial Yuan OpenData API
specification ("肆、裁判書異動注意事項" #2):
  - Detects removed/non-public judgments from:
      1) JDoc API returning {"error": "查無資料..."}
      2) OpenData category 051 `Delete-Infor` files
  - Applies deletion/redaction for each removed JID:
      1) Fulltext & derived tables cleanup (delete or tombstone without content)
      2) Remove JID from local `jid_index/` (`<roc_year>.txt.gz` + `manifest.json`)
      3) Remove site case page (`src/data/cases/<slug>.json`) and screenshots
         (`public/screenshots/<slug>/`) — ONLY when `--apply` is explicitly passed
      4) Redact references in other cases' `citations[]`: preserve docket/caseNumber,
         remove `fjudUrl`, `fjudPdfUrl`, `localSlug`, `omittedText`, `sourceLocation`,
         and transcribed `summary`
      5) Append to `deletion_log` (JID, source, detected_date, processed_at; NO content)
  - Supports `--check-cases` (00:00-06:00 CST) to verify public status of all
    site cases and their cited judgments via Auth + JDoc without auto-removing.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from typing import Callable

AUTH_URL = "https://data.judicial.gov.tw/jdg/api/Auth"
JDOC_URL = "https://data.judicial.gov.tw/jdg/api/JDoc"

JID_RE = re.compile(
    r"([A-Z0-9]{3,6}),(\d{1,3}),([^,\s/\\;\"']{1,16}),(\d{1,8}),(\d{8}),(\d{1,4})",
    re.I,
)

CST = timezone(timedelta(hours=8))

REDACTED_SUMMARY_NOTICE = (
    "（此被引裁判已從司法院系統移除或不公開，依規範移除摘錄內容，僅保留字號）"
)


@dataclass
class DeletionRecord:
    jid: str
    source: str  # "jdoc_not_found" | "delete_infor"
    detected_date: str  # YYYY-MM-DD
    reason: str = ""


def normalize_jid(jid: str) -> str:
    """Normalize a 6-part JID string (uppercase court code, trimmed parts)."""
    parts = [p.strip() for p in jid.strip().split(",")]
    if len(parts) != 6:
        return jid.strip()
    parts[0] = parts[0].upper()
    return ",".join(parts)


def is_valid_jid(jid: str) -> bool:
    return bool(JID_RE.fullmatch(jid.strip()))


def detect_jdoc_removal(jdoc_response: dict | None) -> tuple[bool, str]:
    """Return (is_removed, reason) from a JDoc API JSON response."""
    if not isinstance(jdoc_response, dict):
        return False, ""
    err = str(jdoc_response.get("error") or "").strip()
    if "查無資料" in err:
        return True, err
    return False, ""


def parse_delete_infor_text(
    text: str,
    detected_date: str | None = None,
) -> list[DeletionRecord]:
    """Parse Delete-Infor content (plain lines, CSV/TSV, JSON, or NDJSON) into DeletionRecords."""
    date_str = detected_date or datetime.now(CST).strftime("%Y-%m-%d")
    records: list[DeletionRecord] = []
    seen: set[str] = set()

    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            items = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                for key in ("list", "DeleteList", "deleteList", "items", "data", "records"):
                    if isinstance(data.get(key), list):
                        items = data[key]
                        break
                if not items and any(k in data for k in ("JID", "jid")):
                    items = [data]
            for item in items:
                if isinstance(item, str):
                    m = JID_RE.search(item)
                    if m:
                        jid = normalize_jid(m.group(0))
                        if jid not in seen:
                            seen.add(jid)
                            records.append(DeletionRecord(jid=jid, source="delete_infor", detected_date=date_str))
                elif isinstance(item, dict):
                    raw_jid = str(item.get("JID") or item.get("jid") or "").strip()
                    m = JID_RE.search(raw_jid) if raw_jid else None
                    if m:
                        jid = normalize_jid(m.group(0))
                        if jid not in seen:
                            seen.add(jid)
                            reason = str(item.get("reason") or item.get("NOTE") or item.get("note") or "")
                            d_date = str(item.get("date") or item.get("DELETE_DATE") or date_str)[:10]
                            records.append(
                                DeletionRecord(
                                    jid=jid,
                                    source="delete_infor",
                                    detected_date=d_date,
                                    reason=reason,
                                )
                            )
            if records:
                return records
        except json.JSONDecodeError:
            pass

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = JID_RE.search(line)
        if m:
            jid = normalize_jid(m.group(0))
            if jid not in seen:
                seen.add(jid)
                records.append(DeletionRecord(jid=jid, source="delete_infor", detected_date=date_str))

    return records


def parse_delete_infor_file(
    file_path: pathlib.Path,
    detected_date: str | None = None,
) -> list[DeletionRecord]:
    """Read a Delete-Infor file (.txt, .csv, .json, .zip, .rar, .7z) and extract DeletionRecords."""
    suffix = file_path.suffix.lower()
    if suffix in (".txt", ".csv", ".tsv", ".json", ".jsonl", ".log"):
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return parse_delete_infor_text(content, detected_date=detected_date)

    if suffix == ".zip":
        import zipfile

        all_text: list[str] = []
        with zipfile.ZipFile(file_path, "r") as zf:
            for name in zf.namelist():
                if not name.endswith("/"):
                    all_text.append(zf.read(name).decode("utf-8", errors="replace"))
        return parse_delete_infor_text("\n".join(all_text), detected_date=detected_date)

    if suffix in (".rar", ".7z"):
        with tempfile.TemporaryDirectory(prefix="lexcite_del_") as tmp:
            tmp_dir = pathlib.Path(tmp)
            if shutil.which("unar"):
                subprocess.check_call(["unar", "-q", "-o", str(tmp_dir), str(file_path)])
            elif shutil.which("7z"):
                subprocess.check_call(["7z", "x", "-y", f"-o{tmp_dir}", str(file_path)], stdout=subprocess.DEVNULL)
            elif suffix == ".rar" and shutil.which("unrar"):
                subprocess.check_call(["unrar", "x", "-y", str(file_path), str(tmp_dir)], stdout=subprocess.DEVNULL)
            else:
                raise RuntimeError(f"No extractor available for {file_path.name}")

            all_text = []
            for p in sorted(tmp_dir.rglob("*")):
                if p.is_file():
                    all_text.append(p.read_text(encoding="utf-8", errors="replace"))
            return parse_delete_infor_text("\n".join(all_text), detected_date=detected_date)

    content = file_path.read_text(encoding="utf-8", errors="replace")
    return parse_delete_infor_text(content, detected_date=detected_date)


def remove_from_jid_index(jid: str, index_dir: pathlib.Path) -> bool:
    """Remove `jid` from `<roc_year>.txt.gz` and update `manifest.json` if present."""
    if not index_dir.exists():
        return False
    norm = normalize_jid(jid)
    parts = norm.split(",")
    if len(parts) < 2:
        return False
    roc_year = parts[1]
    gz_path = index_dir / f"{roc_year}.txt.gz"
    if not gz_path.is_file():
        return False

    with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()

    new_lines: list[str] = []
    removed = False
    for line in lines:
        line_jid = line.split("\t", 1)[0].strip()
        if normalize_jid(line_jid) == norm:
            removed = True
            continue
        new_lines.append(line)

    if not removed:
        return False

    with gzip.open(gz_path, "wt", encoding="utf-8") as f:
        if new_lines:
            f.write("\n".join(new_lines) + "\n")

    manifest_path = index_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            years = manifest.get("years")
            if isinstance(years, dict) and roc_year in years and isinstance(years[roc_year], dict):
                years[roc_year]["count"] = len(new_lines)
            manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (json.JSONDecodeError, OSError):
            pass

    return True


def remove_from_data_store(
    jid: str,
    data_dir: pathlib.Path,
    deleted_date: str,
) -> list[str]:
    """
    Remove `jid` from local Parquet/JSON derived stores or write tombstone rows.
    Returns list of modified artifact paths.
    """
    if not data_dir.exists():
        return []
    norm = normalize_jid(jid)
    modified: list[str] = []

    # 1. Remove cached raw fulltext files if present (e.g. <jid>.json / <jid>.txt)
    for pattern in (f"{norm}.*", f"{norm.replace(',', '-')}.*"):
        for p in data_dir.rglob(pattern):
            if p.is_file():
                p.unlink()
                modified.append(f"deleted_file:{p}")

    # 2. If Parquet files exist and duckdb is installed, rewrite without `jid`
    parquet_files = list(data_dir.rglob("*.parquet"))
    if parquet_files:
        try:
            import duckdb  # type: ignore

            con = duckdb.connect(":memory:")
            for pq in parquet_files:
                cols = [r[0] for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(pq)]).fetchall()]
                if "jid" not in cols:
                    continue
                cnt = con.execute("SELECT COUNT(*) FROM read_parquet(?) WHERE jid = ?", [str(pq), norm]).fetchone()[0]
                if cnt > 0:
                    tmp_pq = pq.with_suffix(".parquet.tmp")
                    con.execute(
                        "COPY (SELECT * FROM read_parquet(?) WHERE jid <> ?) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
                        [str(pq), norm, str(tmp_pq)],
                    )
                    tmp_pq.replace(pq)
                    modified.append(f"pruned_parquet:{pq}")
            con.close()
        except ImportError:
            pass

    # 3. Record tombstone in data_dir/tombstones.jsonl (only jid + deleted_date, no content)
    tombstone_path = data_dir / "tombstones.jsonl"
    entry = {"jid": norm, "deleted_date": deleted_date}
    with tombstone_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    modified.append(f"tombstone:{tombstone_path}")
    return modified


def remove_case_page_and_screenshots(
    jid: str,
    cases_dir: pathlib.Path,
    screenshots_dir: pathlib.Path,
    apply: bool = False,
) -> list[str]:
    """
    Find (and if apply=True, delete) website case JSON and screenshot folder for `jid`.
    """
    norm = normalize_jid(jid)
    actions: list[str] = []
    if not cases_dir.exists():
        return actions

    for case_file in sorted(cases_dir.glob("*.json")):
        try:
            data = json.loads(case_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        raw_jid = str(data.get("fjudId") or "").strip()
        file_jid = normalize_jid(raw_jid) if is_valid_jid(raw_jid) else (extract_jid_from_fjud_url(str(data.get("fjudUrl") or "")) or "")
        if file_jid == norm:
            slug = str(data.get("slug") or case_file.stem)
            shot_dir = screenshots_dir / slug
            if apply:
                case_file.unlink()
                actions.append(f"deleted_case:{case_file.name}")
                if shot_dir.exists():
                    shutil.rmtree(shot_dir)
                    actions.append(f"deleted_screenshots:{slug}")
            else:
                actions.append(f"would_delete_case:{case_file.name}")
                if shot_dir.exists():
                    actions.append(f"would_delete_screenshots:{slug}")
    return actions


def redact_citation_references(
    jid: str,
    cases_dir: pathlib.Path,
    apply: bool = False,
) -> list[str]:
    """
    In other cases' `citations[]`, keep docket/caseNumber (`id`, `caseNumber`, `court`,
    `caseCategory`, `rocDate`), but remove `fjudUrl`, `fjudPdfUrl`, `localSlug`,
    `omittedText`, `sourceLocation`, and transcribed `summary`.
    """
    norm = normalize_jid(jid)
    actions: list[str] = []
    if not cases_dir.exists():
        return actions

    for case_file in sorted(cases_dir.glob("*.json")):
        try:
            data = json.loads(case_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        changed = False
        for cit in data.get("citations", []):
            raw_cit_jid = str(cit.get("fjudId") or "").strip()
            cit_jid = normalize_jid(raw_cit_jid) if is_valid_jid(raw_cit_jid) else ""
            cit_url = str(cit.get("fjudUrl") or "")
            url_jid = extract_jid_from_fjud_url(cit_url) or ""
            matches = (cit_jid == norm) or (url_jid == norm)
            if not matches:
                continue

            if (
                cit.get("fjudUrl")
                or cit.get("fjudPdfUrl") is not None
                or "localSlug" in cit
                or cit.get("omittedText") is not None
                or cit.get("sourceLocation")
                or cit.get("summary") != REDACTED_SUMMARY_NOTICE
            ):
                changed = True
                if apply:
                    cit["fjudUrl"] = ""
                    cit["fjudPdfUrl"] = None
                    cit.pop("localSlug", None)
                    cit["omittedText"] = None
                    cit["sourceLocation"] = ""
                    cit["summary"] = REDACTED_SUMMARY_NOTICE

        if changed:
            if apply:
                case_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                actions.append(f"redacted_citations_in:{case_file.name}")
            else:
                actions.append(f"would_redact_citations_in:{case_file.name}")

    return actions


def append_deletion_log(
    log_path: pathlib.Path,
    record: DeletionRecord,
    actions: list[str],
) -> None:
    """Write deletion audit entry without any judgment content."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "jid": normalize_jid(record.jid),
        "source": record.source,
        "detected_date": record.detected_date,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "actions": actions,
    }
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def apply_deletion_records(
    records: list[DeletionRecord],
    cases_dir: pathlib.Path,
    screenshots_dir: pathlib.Path,
    index_dir: pathlib.Path | None = None,
    data_dir: pathlib.Path | None = None,
    log_path: pathlib.Path | None = None,
    apply: bool = False,
) -> list[dict]:
    """Process a list of DeletionRecords end-to-end."""
    results: list[dict] = []
    for rec in records:
        norm = normalize_jid(rec.jid)
        actions: list[str] = []

        if data_dir and apply:
            actions.extend(remove_from_data_store(norm, data_dir, rec.detected_date))
        if index_dir and apply:
            if remove_from_jid_index(norm, index_dir):
                actions.append(f"removed_from_jid_index:{norm}")

        actions.extend(remove_case_page_and_screenshots(norm, cases_dir, screenshots_dir, apply=apply))
        actions.extend(redact_citation_references(norm, cases_dir, apply=apply))

        if log_path and apply:
            append_deletion_log(log_path, rec, actions)

        results.append({**asdict(rec), "jid": norm, "actions": actions, "applied": apply})
    return results


def post_json(url: str, payload: dict, timeout: int = 30) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "LexCite-Compliance/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def default_auth(user: str, password: str) -> str:
    res = post_json(AUTH_URL, {"user": user, "password": password})
    token = res.get("Token") or res.get("token")
    if not token:
        raise RuntimeError(f"Auth failed: {res.get('error', 'unknown error')}")
    return str(token)


def default_jdoc(token: str, jid: str) -> dict:
    return post_json(JDOC_URL, {"token": token, "j": jid})


def extract_jid_from_fjud_url(url: str) -> str | None:
    if not url:
        return None
    parsed = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(parsed.query)
    raw = (qs.get("id") or [""])[0]
    if raw:
        m = JID_RE.search(urllib.parse.unquote(raw))
        if m:
            return normalize_jid(m.group(0))
    return None


def collect_site_jids(cases_dir: pathlib.Path) -> list[dict]:
    """Collect all 6-part JIDs for site cases and their citations."""
    items: list[dict] = []
    seen: set[str] = set()
    parsed_cases: list[tuple[pathlib.Path, dict]] = []
    for case_file in sorted(cases_dir.glob("*.json")):
        data = json.loads(case_file.read_text(encoding="utf-8"))
        parsed_cases.append((case_file, data))
        main_jid = normalize_jid(str(data.get("fjudId") or ""))
        if main_jid and is_valid_jid(main_jid) and main_jid not in seen:
            seen.add(main_jid)
            items.append({"jid": main_jid, "role": "case", "source_file": case_file.name})

    for case_file, data in parsed_cases:
        for cit in data.get("citations", []):
            cjid = str(cit.get("fjudId") or "").strip()
            if not is_valid_jid(cjid):
                cjid = extract_jid_from_fjud_url(str(cit.get("fjudUrl") or "")) or ""
            else:
                cjid = normalize_jid(cjid)
            if cjid and is_valid_jid(cjid) and cjid not in seen:
                seen.add(cjid)
                items.append(
                    {
                        "jid": cjid,
                        "role": "citation",
                        "citation_id": cit.get("id", ""),
                        "source_file": case_file.name,
                    }
                )
    return items


def jdoc_skip_reason(jid: str) -> str | None:
    """Return a skip reason if `jid` is outside JDoc API's supported scope."""
    parts = normalize_jid(jid).split(",")
    if len(parts) != 6:
        return None
    court, roc_year_str, _, _, jdate, _ = parts
    try:
        roc_year = int(roc_year_str)
    except ValueError:
        roc_year = 999
    if jdate < "19960101" or roc_year < 85:
        return "pre_1996_not_in_jdoc"
    if len(court) >= 4 and court[3] == "U":
        return "family_court_unsupported_by_jdoc"
    return None


def check_cases_via_jdoc(
    cases_dir: pathlib.Path,
    auth_fn: Callable[[], str] | None = None,
    jdoc_fn: Callable[[str, str], dict] | None = None,
    now_cst: datetime | None = None,
    force: bool = False,
    throttle_seconds: float = 0.5,
) -> dict:
    """
    Check public status of all 7 cases and their cited JIDs via JDoc API.
    Pre-1996 judgments and family-court ('U') dockets are outside JDoc's API scope: they are
    reported as "unchecked" (never counted as public) and must be covered by Delete-Infor
    matching and the monthly manual FJUD check (item 16-1).
    Enforces 00:00-06:00 CST service window unless `force=True`, and throttles
    requests by `throttle_seconds` (>= 0.5s in production).
    Never modifies or deletes any site files.
    """
    current_cst = now_cst or datetime.now(CST)
    if not force and not (0 <= current_cst.hour < 6):
        raise RuntimeError(
            f"JDoc API is only available 00:00-06:00 CST (current: {current_cst.strftime('%H:%M')} CST). "
            "Use --force to override for testing."
        )

    items = collect_site_jids(cases_dir)
    if auth_fn is None:
        user = (
            os.environ.get("JUDICIAL_API_USER")
            or os.environ.get("judicialid")
            or os.environ.get("OPENDATA_USER")
            or ""
        ).strip()
        pwd = (
            os.environ.get("JUDICIAL_API_PASSWORD")
            or os.environ.get("judicialpasswd")
            or os.environ.get("OPENDATA_PWD")
            or ""
        ).strip()
        if not user or not pwd:
            raise RuntimeError("Missing JUDICIAL_API_USER / JUDICIAL_API_PASSWORD (or judicialid / judicialpasswd) environment variables.")
        token = default_auth(user, pwd)
    else:
        token = auth_fn()

    call_jdoc = jdoc_fn or default_jdoc
    public_list: list[dict] = []
    removed_list: list[dict] = []
    error_list: list[dict] = []
    unchecked_list: list[dict] = []
    called_count = 0

    for item in items:
        jid = item["jid"]
        skip_reason = jdoc_skip_reason(jid)
        if skip_reason:
            unchecked_list.append({**item, "status": "unchecked", "reason": skip_reason})
            continue

        if called_count > 0 and throttle_seconds > 0:
            time.sleep(throttle_seconds)
        called_count += 1
        try:
            resp = call_jdoc(token, jid)
            is_removed, reason = detect_jdoc_removal(resp)
            if is_removed:
                removed_list.append({**item, "status": "removed", "reason": reason})
            elif resp.get("error"):
                error_list.append({**item, "status": "error", "reason": str(resp.get("error"))})
            else:
                public_list.append({**item, "status": "public"})
        except Exception as exc:
            error_list.append({**item, "status": "error", "reason": str(exc)})

    return {
        "checked_at": datetime.now(CST).isoformat(),
        "total": len(items),
        "public_count": len(public_list),
        "removed_count": len(removed_list),
        "error_count": len(error_list),
        "unchecked_count": len(unchecked_list),
        "removed": removed_list,
        "errors": error_list,
        "unchecked": unchecked_list,
        "public": public_list,
    }


def summary_line(report: dict) -> str:
    """One log line with the four outcomes kept apart; unchecked is never folded into public."""
    return (
        f"SUMMARY total={report['total']} public={report['public_count']} removed={report['removed_count']} "
        f"error={report['error_count']} unchecked={report['unchecked_count']}"
    )


def find_site_hits(records: list[DeletionRecord], cases_dir: pathlib.Path) -> list[dict]:
    """
    Site JIDs (cases and citations, including family-court and pre-1996 JIDs that JDoc
    cannot check) that appear in a removal list such as Delete-Infor.
    """
    removed = {normalize_jid(r.jid): r for r in records}
    hits = []
    for item in collect_site_jids(cases_dir):
        rec = removed.get(item["jid"])
        if rec:
            hits.append({**item, "source": rec.source, "detected_date": rec.detected_date})
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description="LexCite removal & non-disclosure compliance processor.")
    parser.add_argument("--check-cases", action="store_true", help="Check public status of all site cases & citations via JDoc (00:00-06:00 CST).")
    parser.add_argument("--force", action="store_true", help="Bypass 00:00-06:00 CST service window check (for testing).")
    parser.add_argument("--delete-infor", type=pathlib.Path, help="Path to a Delete-Infor file (.txt/.csv/.json/.zip/.rar/.7z).")
    parser.add_argument("--jids", nargs="*", default=[], help="Explicitly removed JIDs to process.")
    parser.add_argument("--cases-dir", type=pathlib.Path, default=pathlib.Path("src/data/cases"))
    parser.add_argument("--screenshots-dir", type=pathlib.Path, default=pathlib.Path("public/screenshots"))
    parser.add_argument("--index-dir", type=pathlib.Path, default=None)
    parser.add_argument("--data-dir", type=pathlib.Path, default=None)
    parser.add_argument("--log-path", type=pathlib.Path, default=None)
    parser.add_argument("--apply", action="store_true", help="Actually delete/redact files (default is dry-run report only).")
    args = parser.parse_args()

    if args.check_cases:
        report = check_cases_via_jdoc(args.cases_dir, force=args.force)
        print(summary_line(report))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["removed_count"] == 0 and report["error_count"] == 0 else 2

    records: list[DeletionRecord] = []
    if args.delete_infor:
        records.extend(parse_delete_infor_file(args.delete_infor))
    today = datetime.now(CST).strftime("%Y-%m-%d")
    for jid in args.jids:
        records.append(DeletionRecord(jid=normalize_jid(jid), source="jdoc_not_found", detected_date=today))

    if not records:
        parser.print_help()
        return 0

    results = apply_deletion_records(
        records=records,
        cases_dir=args.cases_dir,
        screenshots_dir=args.screenshots_dir,
        index_dir=args.index_dir,
        data_dir=args.data_dir,
        log_path=args.log_path,
        apply=args.apply,
    )
    hits = find_site_hits(records, args.cases_dir)
    print(f"SITE_HITS {len(hits)} of {len(records)} removal record(s) match site cases/citations.")
    for h in hits:
        print(f"  HIT {h['role']} {h['jid']} ({h['source_file']}, {h['source']} {h['detected_date']})")
    print(json.dumps(results, ensure_ascii=False, indent=2))
    # Site hits found without --apply: report first and exit non-zero so the run is noticed.
    return 2 if hits and not args.apply else 0


if __name__ == "__main__":
    sys.exit(main())
