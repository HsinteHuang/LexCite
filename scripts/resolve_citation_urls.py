#!/usr/bin/env python3
"""
Resolve cited judgments' exact 6-part Judicial Yuan JIDs and direct URLs
(`https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=...`) using:
  1. Already-indexed cases in `src/data/cases/*.json` (populates `localSlug` too)
  2. Lightweight per-ROC-year JID index (`<roc_year>.txt.gz`) from:
     - `--index-dir` (local folder)
     - Google Drive `jid_index/` subfolder inside `GDRIVE_FOLDER_ID`
     - GitHub Release `jid-index` assets (fallback)

Usage:
  python3 scripts/resolve_citation_urls.py
  python3 scripts/resolve_citation_urls.py --case src/data/cases/TPHV-114-重上-286-20261103-1.json
  python3 scripts/resolve_citation_urls.py --index-dir /path/to/jid_index --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import tempfile
import urllib.parse
import urllib.request
from collections import defaultdict

from build_jid_index import (
    DEFAULT_RELEASE_TAG,
    INDEX_SUBFOLDER_NAME,
    build_drive_service,
    download_drive_bytes,
    find_drive_subfolder,
    gh_release_available,
    gh_release_download_asset,
    list_drive_index_files,
    parse_gz_jids,
)
from opendata_sync import load_local_env

CASE_CORE_RE = re.compile(r"(\d{1,3})\s*年度?\s*([\u4e00-\u9fff]{1,10})字第\s*(\d+)\s*號")
ROC_DATE_RE = re.compile(r"民國\s*(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")

COURT_NAME_TO_PREFIXES: dict[str, list[str]] = {
    "最高法院": ["TPS"],
    "臺灣高等法院": ["TPH"],
    "臺灣高等法院臺中分院": ["TCH"],
    "臺灣高等法院臺南分院": ["TNH"],
    "臺灣高等法院高雄分院": ["KSH"],
    "臺灣高等法院花蓮分院": ["HLH"],
    "福建高等法院金門分院": ["KMH"],
    "臺灣臺北地方法院": ["TPD"],
    "臺灣士林地方法院": ["SLD"],
    "臺灣新北地方法院": ["PCD"],
    "臺灣桃園地方法院": ["TYD"],
    "臺灣新竹地方法院": ["SCD"],
    "臺灣苗栗地方法院": ["MLD"],
    "臺灣臺中地方法院": ["TCD"],
    "臺灣南投地方法院": ["NTD"],
    "臺灣彰化地方法院": ["CHD"],
    "臺灣雲林地方法院": ["ULD"],
    "臺灣嘉義地方法院": ["CYD"],
    "臺灣臺南地方法院": ["TND"],
    "臺灣高雄地方法院": ["KSD"],
    "臺灣橋頭地方法院": ["CTD"],
    "臺灣屏東地方法院": ["PTD"],
    "臺灣臺東地方法院": ["TTD"],
    "臺灣花蓮地方法院": ["HLD"],
    "臺灣宜蘭地方法院": ["ILD"],
    "臺灣基隆地方法院": ["KLD"],
    "臺灣澎湖地方法院": ["PHD"],
    "福建金門地方法院": ["KMD"],
    "福建連江地方法院": ["LCD"],
    "最高行政法院": ["TPA", "STP"],
    "臺北高等行政法院": ["TPB"],
    "臺中高等行政法院": ["TCB"],
    "高雄高等行政法院": ["KSB"],
    "智慧財產及商業法院": ["IPC"],
    "智慧財產法院": ["IPC"],
    "懲戒法院": ["TPP"],
    "公務員懲戒委員會": ["TPP"],
    "臺灣高雄少年及家事法院": ["KSY"],
}

# Case words that strongly identify court level even if the parser inherited the wrong court name
HIGH_OR_SUPREME_UNIQUE_WORDS = {
    "台上",
    "台簡上",
    "台抗",
    "台聲",
    "台再",
    "台上大",
    "台抗大",
    "國審上重訴",
    "國審上訴",
    "重上",
    "重上更一",
    "重上更二",
    "家上更一",
    "上更一",
    "上更二",
    "上易",
    "重勞上",
}


def is_direct_fjud_url(url: str | None) -> bool:
    if not url:
        return False
    return bool(re.search(r"/FJUD/data\.aspx\?", url, re.I) and re.search(r"[?&]id=", url, re.I))


def build_fjud_data_url(jid: str) -> str:
    encoded = urllib.parse.quote(jid, safe="")
    return f"https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id={encoded}"


def probe_fjud_by_roc_date(
    court3: str,
    type_letter: str,
    year: str,
    word: str,
    num: str,
    jdate: str,
) -> str | None:
    """Fallback: probe FJUD directly when jid_index lacks the year but rocDate (jdate) is known."""
    c4 = f"{court3}{type_letter}"
    for suffix in (",1", ",2", "", ",3"):
        jid = f"{c4},{year},{word},{num},{jdate}{suffix}"
        url = build_fjud_data_url(jid)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LexCite-Resolve/1.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                html = resp.read(16384).decode("utf-8", errors="ignore")
            if "查無資料" not in html and (word in html or num in html):
                return jid
        except Exception:
            continue
    return None


def format_roc_date_from_jdate(jdate: str) -> str | None:
    if not re.match(r"^\d{8}$", jdate or ""):
        return None
    y, m, d = int(jdate[:4]), int(jdate[4:6]), int(jdate[6:8])
    roc_y = y - 1911
    if roc_y <= 0:
        return None
    return f"民國 {roc_y} 年 {m:02d} 月 {d:02d} 日"


def parse_roc_date_to_jdate(roc_date: str | None) -> str | None:
    if not roc_date:
        return None
    m = ROC_DATE_RE.search(roc_date)
    if not m:
        return None
    y = int(m.group(1)) + 1911
    mo = int(m.group(2))
    d = int(m.group(3))
    return f"{y:04d}{mo:02d}{d:02d}"


def extract_case_core(text: str) -> tuple[str, str, str] | None:
    m = CASE_CORE_RE.search(text or "")
    if not m:
        return None
    return str(int(m.group(1))), m.group(2), str(int(m.group(3)))


def infer_type_letter(case_category: str | None, citation_id: str | None = None) -> str | None:
    if citation_id:
        prefix = citation_id.split("-", 1)[0].split(",", 1)[0].strip().upper()
        if len(prefix) == 4 and prefix[3] in {"V", "M", "A", "P", "C"}:
            return prefix[3]
    cat = case_category or ""
    if "民事" in cat:
        return "V"
    if "刑事" in cat:
        return "M"
    if "行政" in cat:
        return "A"
    if "懲戒" in cat:
        return "P"
    if "憲法" in cat:
        return "C"
    return None


def infer_court_prefixes(court: str | None, citation_id: str | None = None) -> list[str]:
    prefixes: list[str] = []
    if citation_id:
        token = citation_id.split("-", 1)[0].split(",", 1)[0].strip().upper()
        if re.match(r"^[A-Z]{3}[VMAPC]?$", token):
            prefixes.append(token[:3])
    if court:
        norm = court.strip().replace("台", "臺")
        # Keep "最高法院" and "智慧財產..." clean; exact match first
        for key, vals in COURT_NAME_TO_PREFIXES.items():
            if key == court.strip() or key == norm:
                for v in vals:
                    if v not in prefixes:
                        prefixes.append(v)
    return prefixes


class YearIndexStore:
    """Lazy-loading cache of per-ROC-year JID index files."""

    def __init__(
        self,
        local_index_dir: pathlib.Path | None = None,
        folder_id: str = "",
        repo: str = "",
        release_tag: str = DEFAULT_RELEASE_TAG,
        drive_service=None,
    ):
        self.local_index_dir = local_index_dir
        self.folder_id = folder_id.strip()
        self.repo = repo.strip()
        self.release_tag = release_tag
        self._drive_service = drive_service
        self._drive_initialized = False
        self._drive_index_folder_id: str | None = None
        self._drive_index_files: dict[str, str] = {}
        self._year_cache: dict[str, dict | None] = {}

    def _init_drive_if_needed(self) -> None:
        if self._drive_initialized:
            return
        self._drive_initialized = True
        if not self.folder_id:
            return
        try:
            if self._drive_service is None:
                self._drive_service = build_drive_service()
            self._drive_index_folder_id = find_drive_subfolder(
                self._drive_service, self.folder_id, INDEX_SUBFOLDER_NAME
            )
            if self._drive_index_folder_id:
                self._drive_index_files = list_drive_index_files(
                    self._drive_service, self._drive_index_folder_id
                )
        except Exception as exc:
            print(f"[INFO] Google Drive index unavailable ({exc}); will check other sources.")
            self._drive_service = None

    def _fetch_year_bytes(self, year: str) -> bytes | None:
        fname = f"{year}.txt.gz"
        if self.local_index_dir and (self.local_index_dir / fname).exists():
            return (self.local_index_dir / fname).read_bytes()

        self._init_drive_if_needed()
        if self._drive_service and self._drive_index_folder_id and fname in self._drive_index_files:
            try:
                return download_drive_bytes(self._drive_service, self._drive_index_files[fname])
            except Exception as exc:
                print(f"[WARN] Failed reading {fname} from Google Drive: {exc}")

        if gh_release_available(self.repo):
            with tempfile.TemporaryDirectory() as td:
                p = gh_release_download_asset(self.repo, self.release_tag, fname, pathlib.Path(td))
                if p:
                    return p.read_bytes()

        if self.repo:
            url = f"https://github.com/{self.repo}/releases/download/{self.release_tag}/{fname}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "LexCite-Resolver/1.0"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    return resp.read()
            except Exception:
                pass
        return None

    def get_year_index(self, year: str) -> dict | None:
        if year in self._year_cache:
            return self._year_cache[year]

        raw = self._fetch_year_bytes(year)
        if not raw:
            self._year_cache[year] = None
            return None

        jids = parse_gz_jids(raw)
        by_c4: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        by_c3: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        by_word: dict[tuple[str, str], list[str]] = defaultdict(list)

        for jid in jids:
            parts = jid.split(",")
            if len(parts) < 6:
                continue
            c4 = parts[0].upper()
            c3 = c4[:3]
            word = parts[2]
            try:
                num = str(int(parts[3]))
            except ValueError:
                num = parts[3]
            by_c4[(c4, word, num)].append(jid)
            by_c3[(c3, word, num)].append(jid)
            by_word[(word, num)].append(jid)

        idx_obj = {"by_c4": by_c4, "by_c3": by_c3, "by_word": by_word, "count": len(jids)}
        self._year_cache[year] = idx_obj
        print(f"Loaded JID index for ROC year {year}: {len(jids):,} entries.")
        return idx_obj

    def resolve(
        self,
        year: str,
        word: str,
        num: str,
        court_prefixes: list[str],
        type_letter: str | None = None,
        preferred_jdate: str | None = None,
    ) -> str | None:
        idx = self.get_year_index(year)
        if not idx:
            return None

        candidates: list[str] = []
        # 1. Exact 4-char court+type match
        if type_letter:
            for c3 in court_prefixes:
                candidates.extend(idx["by_c4"].get((f"{c3}{type_letter}", word, num), []))

        # 2. 3-char court prefix match
        if not candidates:
            for c3 in court_prefixes:
                candidates.extend(idx["by_c3"].get((c3, word, num), []))

        # 3. Fallback by (word, num) when word is distinctive or yields a single unique match
        if not candidates:
            word_hits = idx["by_word"].get((word, num), [])
            if type_letter:
                typed_hits = [j for j in word_hits if j.split(",")[0].upper().endswith(type_letter)]
                if typed_hits:
                    word_hits = typed_hits
            if len(word_hits) == 1:
                candidates = word_hits
            elif word in HIGH_OR_SUPREME_UNIQUE_WORDS and word_hits:
                # Prefer unique court code among hits
                courts_seen = {j.split(",")[0][:3] for j in word_hits}
                if len(courts_seen) == 1:
                    candidates = word_hits

        if not candidates:
            return None

        # Deduplicate preserving order
        candidates = list(dict.fromkeys(candidates))

        if preferred_jdate:
            exact_date = [j for j in candidates if j.split(",")[4] == preferred_jdate]
            if exact_date:
                candidates = exact_date

        # Prefer latest JDATE (usually final judgment on merits), then smallest seq
        def _sort_key(jid: str):
            p = jid.split(",")
            jdate = p[4] if len(p) > 4 else "00000000"
            try:
                seq = int(p[5])
            except Exception:
                seq = 999
            return (jdate, -seq)

        candidates.sort(key=_sort_key, reverse=True)
        return candidates[0]


def load_local_cases_map(cases_dir: pathlib.Path) -> tuple[dict[str, dict], dict[tuple[str, str, str, str], dict], dict[tuple[str, str, str], list[dict]]]:
    by_fjud_id: dict[str, dict] = {}
    by_court_core: dict[tuple[str, str, str, str], dict] = {}
    by_core: dict[tuple[str, str, str], list[dict]] = defaultdict(list)

    if not cases_dir.exists():
        return by_fjud_id, by_court_core, by_core

    for p in sorted(cases_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        fjud_id = data.get("fjudId") or ""
        if fjud_id:
            by_fjud_id[fjud_id] = data
        core = extract_case_core(data.get("caseNumber") or "")
        if core:
            y, w, n = core
            court = (data.get("court") or "").strip()
            by_court_core[(court, y, w, n)] = data
            by_core[(y, w, n)].append(data)
    return by_fjud_id, by_court_core, by_core


def resolve_case_file(
    case_path: pathlib.Path,
    store: YearIndexStore,
    cases_dir: pathlib.Path | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> tuple[int, int]:
    """
    Resolve citation URLs for a single case JSON file.
    Returns (resolved_count, total_citations).
    """
    data = json.loads(case_path.read_text(encoding="utf-8"))
    citations = data.get("citations") or []
    if not citations:
        return 0, 0

    c_dir = cases_dir or case_path.parent
    by_fjud_id, by_court_core, by_core = load_local_cases_map(c_dir)
    self_slug = data.get("slug") or ""

    changed = False
    resolved_cnt = 0

    for cit in citations:
        core = extract_case_core(cit.get("caseNumber") or "")
        already_direct = is_direct_fjud_url(cit.get("fjudUrl"))

        # 1. Cross-link against existing local cases first
        local_match = None
        if cit.get("fjudId") and cit["fjudId"] in by_fjud_id:
            local_match = by_fjud_id[cit["fjudId"]]
        elif core:
            y, w, n = core
            court = (cit.get("court") or "").strip()
            local_match = by_court_core.get((court, y, w, n))
            if not local_match:
                hits = by_core.get((y, w, n), [])
                if len(hits) == 1:
                    local_match = hits[0]

        if local_match and local_match.get("slug") != self_slug:
            if not cit.get("localSlug"):
                cit["localSlug"] = local_match["slug"]
                changed = True
            if not cit.get("fjudId") and local_match.get("fjudId"):
                cit["fjudId"] = local_match["fjudId"]
                changed = True
            if (not already_direct or force) and is_direct_fjud_url(local_match.get("fjudUrl")):
                cit["fjudUrl"] = local_match["fjudUrl"]
                already_direct = True
                changed = True
            if not cit.get("fjudPdfUrl") and local_match.get("fjudPdfUrl"):
                cit["fjudPdfUrl"] = local_match["fjudPdfUrl"]
                changed = True
            if not cit.get("rocDate") and local_match.get("rocDate"):
                cit["rocDate"] = local_match["rocDate"]
                changed = True
            if already_direct:
                resolved_cnt += 1
                continue

        if already_direct and not force:
            resolved_cnt += 1
            continue

        if not core:
            continue

        y, w, n = core
        prefixes = infer_court_prefixes(cit.get("court"), cit.get("id"))
        type_letter = infer_type_letter(cit.get("caseCategory"), cit.get("id"))
        pref_jdate = parse_roc_date_to_jdate(cit.get("rocDate"))

        jid = store.resolve(
            year=y,
            word=w,
            num=n,
            court_prefixes=prefixes,
            type_letter=type_letter,
            preferred_jdate=pref_jdate,
        )
        if not jid and pref_jdate and prefixes and type_letter:
            jid = probe_fjud_by_roc_date(prefixes[0], type_letter, y, w, n, pref_jdate)
        if not jid:
            continue

        cit["fjudId"] = jid
        cit["fjudUrl"] = build_fjud_data_url(jid)
        if not cit.get("rocDate"):
            roc = format_roc_date_from_jdate(jid.split(",")[4])
            if roc:
                cit["rocDate"] = roc
        changed = True
        resolved_cnt += 1

    if changed and not dry_run:
        case_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return resolved_cnt, len(citations)


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description="Resolve direct Judicial Yuan URLs for cited judgments.")
    parser.add_argument("--case", default="", help="Optional single case JSON file path")
    parser.add_argument("--cases-dir", default="src/data/cases", help="Directory containing case JSON files")
    parser.add_argument("--index-dir", default="", help="Optional local directory containing <year>.txt.gz index files")
    parser.add_argument("--release-tag", default=DEFAULT_RELEASE_TAG, help="GitHub Release tag for fallback index")
    parser.add_argument("--force", action="store_true", help="Re-resolve even if fjudUrl is already a direct link")
    parser.add_argument("--dry-run", action="store_true", help="Preview resolution counts without writing files")
    args = parser.parse_args()

    cases_dir = pathlib.Path(args.cases_dir)
    targets = [pathlib.Path(args.case)] if args.case else sorted(cases_dir.glob("*.json"))

    store = YearIndexStore(
        local_index_dir=pathlib.Path(args.index_dir).expanduser() if args.index_dir else None,
        folder_id=os.environ.get("GDRIVE_FOLDER_ID", ""),
        repo=os.environ.get("GITHUB_REPOSITORY", ""),
        release_tag=args.release_tag,
    )

    grand_resolved = 0
    grand_total = 0
    summary_rows: list[str] = []

    for p in targets:
        res, tot = resolve_case_file(p, store, cases_dir=cases_dir, force=args.force, dry_run=args.dry_run)
        grand_resolved += res
        grand_total += tot
        print(f"  {p.name}: {res}/{tot} citations have direct FJUD links")
        summary_rows.append(f"| `{p.name}` | {res} / {tot} |")

    print(f"\nTOTAL RESOLVED: {grand_resolved}/{grand_total} citations.")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        lines = [
            "## 引用判決連結回填摘要",
            "",
            f"- **已定位直連總數**：`{grand_resolved} / {grand_total}`",
            "",
            "| 案件 JSON | 已定位引用連結 |",
            "| :--- | ---: |",
            *summary_rows,
            "",
        ]
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
