#!/usr/bin/env python3
"""
LexCite Local DuckDB + Parquet Converter (30-Year OpenData Archive -> 4-Table Star Schema).

Follows DuckDB_table.md, Daily_Sync_Design.md, and AGENTS.md:
  - Step 1: Extract monthly .rar/.7z/.zip archives to lossless
      judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet
      (ORDER BY jid, ZSTD compression, ROW_GROUP_SIZE 10000).
  - Step 2: Derive 3 versioned analytical tables from judgments_fulltext:
      judgments/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet
      citation_edges/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet
      statute_mentions/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet
  - Partition keys (`extractor_version`, `pkg_year`, `pkg_month`) are stored ONLY in
    Hive partition paths, NOT duplicated as columns inside Parquet files.
  - `change_date` is the PACKAGE date (Update date in the archive name), not the judgment
    date, so `judgments_latest` (change_date DESC, ingested_at DESC) picks the newest version.
  - Judgments removed by the Judicial Yuan (tombstones.jsonl / --exclude-jids-file) are
    never written (compliance, see Daily_Sync_Design.md section 5).
  - Every JSON file is counted; unreadable files or records without JID abort the month
    unless --allow-errors is given, so data is never dropped silently.
  - Resumable via `synced_rar_manifest.json` in `PARQUET_DIR`.
  - Reads `LEXCITE_ARCHIVE_DIR` (fallback `RAR_DIR`, `DOWNLOAD_DIR`) and
    `LEXCITE_PARQUET_DIR` (fallback `PARQUET_DIR`).
"""

from __future__ import annotations

import argparse
import calendar
import gzip
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_EXTRACTOR_VERSION = "v1.0.0"
ARCHIVE_EXTS = (".rar", ".7z", ".zip")

# Accepted monthly archive names (stem, extension removed):
#   199601                      -> plain monthly package
#   199605--(20240315Update)    -> official OpenData repackage (Update date 2024-03-15)
#   202501_Update1 / 202501-Update1 -> legacy numbered update
PKG_PLAIN_RE = re.compile(r"^((?:19|20)\d{2})(0[1-9]|1[0-2])$")
PKG_DATED_UPDATE_RE = re.compile(r"^((?:19|20)\d{2})(0[1-9]|1[0-2])\s*-+\s*\(\s*(\d{8})\s*Update\s*\)$", re.I)
PKG_NUMBERED_UPDATE_RE = re.compile(r"^((?:19|20)\d{2})(0[1-9]|1[0-2])[_-]Update(\d+)$", re.I)

# Court code (first 3 letters of JID) -> name. Unknown codes are kept as the raw code and
# reported by --verify so the table can be completed from real data.
COURT_PREFIX_MAP = {
    "TPC": "司法院（含憲法法庭）",
    "TPS": "最高法院",
    "TPA": "最高行政法院",
    "TPB": "臺北高等行政法院",
    "TCB": "臺中高等行政法院",
    "KSB": "高雄高等行政法院",
    "TPH": "臺灣高等法院",
    "TCH": "臺灣高等法院臺中分院",
    "TNH": "臺灣高等法院臺南分院",
    "KSH": "臺灣高等法院高雄分院",
    "HLH": "臺灣高等法院花蓮分院",
    "KMH": "福建高等法院金門分院",
    "IPC": "智慧財產及商業法院",
    "TPD": "臺灣臺北地方法院",
    "SLD": "臺灣士林地方法院",
    "PCD": "臺灣新北地方法院",
    "ILD": "臺灣宜蘭地方法院",
    "KLD": "臺灣基隆地方法院",
    "TYD": "臺灣桃園地方法院",
    "SCD": "臺灣新竹地方法院",
    "MLD": "臺灣苗栗地方法院",
    "TCD": "臺灣臺中地方法院",
    "CHD": "臺灣彰化地方法院",
    "NTD": "臺灣南投地方法院",
    "ULD": "臺灣雲林地方法院",
    "CYD": "臺灣嘉義地方法院",
    "TND": "臺灣臺南地方法院",
    "KSD": "臺灣高雄地方法院",
    "CTD": "臺灣橋頭地方法院",
    "PTD": "臺灣屏東地方法院",
    "TTD": "臺灣臺東地方法院",
    "HLD": "臺灣花蓮地方法院",
    "PHD": "臺灣澎湖地方法院",
    "KMD": "福建金門地方法院",
    "LCD": "福建連江地方法院",
    "KSY": "臺灣高雄少年及家事法院",
}

CASE_TYPE_MAP = {
    "V": "民事",
    "M": "刑事",
    "A": "行政",
    "P": "懲戒",
    "C": "憲法",
    "U": "家事",
}

# Court name as written in judgment text -> court code (exact match only).
COURT_TO_PREFIX = {name: code for code, name in COURT_PREFIX_MAP.items()}
COURT_TO_PREFIX.update(
    {
        "智慧財產法院": "IPC",
        "司法院憲法法庭": "TPC",
    }
)

DISPOSITION_HEAD_RE = re.compile(r"主\s*文\s*[\r\n]+")
# Section that follows 主文; headings are often spaced with full-width blanks ("犯　罪　事　實").
DISPOSITION_END_RE = re.compile(
    r"\r?\n\s*(?:犯\s*罪\s*事\s*實|事\s*實(?:\s*及\s*理\s*由)?|理\s*由|中\s*華\s*民\s*[國国])"
)

# Numbers appear as Arabic, full-width, or Chinese numerals in older judgments
# ("第二條第三款", "八十二年度台上字第二二四八號").
NUM = r"[0-9０-９〇零○一二三四五六七八九十百千]+"
_FULLWIDTH = str.maketrans("０１２３４５６７８９", "0123456789")
_CN_DIGITS = {"〇": 0, "零": 0, "○": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def to_int(raw: str) -> int | None:
    """'1663' / '１６６３' / '二二四八' / '八十二' / '一百零五' -> int."""
    t = str(raw or "").strip().translate(_FULLWIDTH)
    if not t:
        return None
    if t.isdigit():
        return int(t)
    if not any(ch in _CN_UNITS for ch in t):  # positional: 二二四八
        if all(ch in _CN_DIGITS for ch in t):
            return int("".join(str(_CN_DIGITS[ch]) for ch in t))
        return None
    total, cur = 0, 0
    for ch in t:
        if ch in _CN_DIGITS:
            cur = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            total += (cur or 1) * _CN_UNITS[ch]
            cur = 0
        else:
            return None
    return total + cur


CASE_CITATION_RE = re.compile(
    r"(?P<court>最高法院|最高行政法院|司法院憲法法庭|憲法法庭"
    r"|(?:臺北|臺中|高雄)高等行政法院"
    r"|臺灣高等法院(?:(?:臺中|臺南|高雄|花蓮)分院)?|福建高等法院金門分院"
    r"|智慧財產(?:及商業)?法院|臺灣高雄少年及家事法院"
    r"|臺灣[\u4e00-\u9fff]{2}地方法院|福建[\u4e00-\u9fff]{2}地方法院)"
    # nums: one number, then "、number" repeats. The separator is required between numbers, so
    # the match is unambiguous; "(?:{NUM}|、)+" nests "+" in "+" and backtracks exponentially on
    # a long numeral run with no closing 號 (hung on 200204, 2026-12-15).
    rf"(?P<year>{NUM})\s*年度?\s*(?P<word>[\u4e00-\u9fff]{{1,6}}?)字第\s*(?P<nums>{NUM}(?:、{NUM})*)\s*號"
    r"(?P<kind>(?:民事|刑事|行政)?(?:判決|裁定|判例))?"
)
_NUM_TOKEN_RE = re.compile(NUM)

STATUTE_RE = re.compile(
    rf"(?P<law>(?:中華民國)?(?:[\u4e00-\u9fff]{{1,14}}(?:法|條例|通則|規則|細則|準則|辦法|標準|憲法)))"
    rf"\s*(?P<articles>第\s*{NUM}\s*條(?:\s*之\s*{NUM})?(?:第\s*{NUM}\s*項)?(?:第\s*{NUM}\s*款)?"
    rf"(?:\s*、\s*第\s*{NUM}\s*條(?:\s*之\s*{NUM})?(?:第\s*{NUM}\s*項)?(?:第\s*{NUM}\s*款)?)*)"
)
# Text before these markers is not part of a law name ("係犯刑法" -> "刑法", "又依民事訴訟法" -> "民事訴訟法").
STATUTE_LEAD_MARKER_RE = re.compile(r"(?:係犯|觸犯|所犯|涉犯|違反|適用|準用|依照|依據|依|核與|法條全文|中華民國|或)")
STATUTE_LEAD_CHARS = "又另再且並及與就對於為受經按據係即核則而故乃應已均亦自此該其如若無有"
STATUTE_PRONOUNS = {"本法", "該法", "前開法", "同法", "此法", "前法", "新法", "舊法", "母法", "上開法"}


def load_local_env() -> None:
    """Load scripts/.env.sync if present."""
    env_file = pathlib.Path(__file__).resolve().parent / ".env.sync"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def resolve_archive_dir(cli_val: pathlib.Path | None) -> pathlib.Path:
    if cli_val is not None:
        return cli_val
    val = (
        os.environ.get("LEXCITE_ARCHIVE_DIR")
        or os.environ.get("RAR_DIR")
        or os.environ.get("DOWNLOAD_DIR")
        or ""
    ).strip()
    if not val:
        raise RuntimeError(
            "Missing archive directory. Set LEXCITE_ARCHIVE_DIR (or RAR_DIR / DOWNLOAD_DIR) or pass --archive-dir."
        )
    return pathlib.Path(val)


def resolve_parquet_dir(cli_val: pathlib.Path | None) -> pathlib.Path:
    if cli_val is not None:
        return cli_val
    val = (os.environ.get("LEXCITE_PARQUET_DIR") or os.environ.get("PARQUET_DIR") or "").strip()
    if not val:
        raise RuntimeError(
            "Missing parquet directory. Set LEXCITE_PARQUET_DIR (or PARQUET_DIR) or pass --parquet-dir."
        )
    return pathlib.Path(val)


def _month_end(year: str, month: str) -> str:
    last = calendar.monthrange(int(year), int(month))[1]
    return f"{year}-{month}-{last:02d}"


def parse_archive_package_info(filename: str) -> dict | None:
    """
    Parse a monthly archive filename.
    Returns dict(pkg_year, pkg_month, source_pkg, pkg_date, sort_key) or None
    (not an archive, a Delete-Infor file, or an unknown name).

    `pkg_date` (YYYY-MM-DD) becomes `change_date`: the Update date when the name carries one,
    otherwise the last day of the package month.
    """
    p = pathlib.Path(filename)
    if p.suffix.lower() not in ARCHIVE_EXTS:
        return None
    stem = p.stem.strip()
    if "delete" in stem.lower():
        return None

    m = PKG_DATED_UPDATE_RE.match(stem)
    if m:
        year, month, upd = m.groups()
        try:
            datetime.strptime(upd, "%Y%m%d")
        except ValueError:
            return None
        pkg_date = f"{upd[:4]}-{upd[4:6]}-{upd[6:8]}"
        return {
            "pkg_year": year,
            "pkg_month": f"{year}{month}",
            "source_pkg": f"{year}{month}_Update{upd}",
            "pkg_date": pkg_date,
            "sort_key": (pkg_date, 0),
        }
    m = PKG_NUMBERED_UPDATE_RE.match(stem)
    if m:
        year, month, num = m.groups()
        return {
            "pkg_year": year,
            "pkg_month": f"{year}{month}",
            "source_pkg": f"{year}{month}_Update{int(num)}",
            "pkg_date": _month_end(year, month),
            "sort_key": (_month_end(year, month), int(num)),
        }
    m = PKG_PLAIN_RE.match(stem)
    if m:
        year, month = m.groups()
        return {
            "pkg_year": year,
            "pkg_month": f"{year}{month}",
            "source_pkg": f"{year}{month}",
            "pkg_date": _month_end(year, month),
            "sort_key": (_month_end(year, month), -1),
        }
    return None


def scan_archives(archive_dir: pathlib.Path) -> tuple[list[dict], list[str]]:
    """
    Return (latest archive per pkg_month, unrecognized archive filenames).
    Unrecognized names are returned so callers can refuse to run instead of skipping silently.
    """
    by_month: dict[str, dict] = {}
    unrecognized: list[str] = []
    for p in sorted(archive_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in ARCHIVE_EXTS:
            continue
        info = parse_archive_package_info(p.name)
        if not info:
            if "delete" not in p.stem.lower():
                unrecognized.append(p.name)
            continue
        prev = by_month.get(info["pkg_month"])
        if prev is None or info["sort_key"] > prev["sort_key"]:
            by_month[info["pkg_month"]] = {
                **info,
                "path": p,
                "filename": p.name,
                "size_bytes": p.stat().st_size,
            }
    return [by_month[k] for k in sorted(by_month)], unrecognized


def select_latest_archives(archive_dir: pathlib.Path) -> list[dict]:
    """Latest archive per pkg_month (see scan_archives for unrecognized names)."""
    return scan_archives(archive_dir)[0]


def find_extractor() -> tuple[str, str]:
    """Find an archive extractor executable (7z, unrar, or unar)."""
    env_path = (os.environ.get("SEVENZIP_PATH") or "").strip()
    if env_path and os.path.isfile(env_path):
        return "7z", env_path
    for exe in ("7z", "7zz", "unrar", "unar"):
        found = shutil.which(exe)
        if found:
            return exe, found
    if os.name == "nt":
        for win_path in (
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\7-Zip\7z.exe"),
        ):
            if os.path.isfile(win_path):
                return "7z", win_path
    raise RuntimeError("No archive extractor found. Install 7-Zip (7z), unrar, or unar, or set SEVENZIP_PATH.")


def extract_archive(archive_path: pathlib.Path, out_dir: pathlib.Path) -> None:
    if archive_path.suffix.lower() == ".zip":
        import zipfile

        with zipfile.ZipFile(archive_path, "r") as zf:
            zf.extractall(out_dir)
        return

    kind, exe_path = find_extractor()
    if kind in ("7z", "7zz"):
        cmd = [exe_path, "x", "-y", f"-o{out_dir}", str(archive_path)]
    elif kind == "unrar":
        cmd = [exe_path, "x", "-y", str(archive_path), str(out_dir)]
    else:
        cmd = [exe_path, "-q", "-f", "-o", str(out_dir), str(archive_path)]

    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"Extraction failed for {archive_path.name}: {res.stderr.strip()}")


def normalize_jid(jid: str) -> str:
    return ",".join(part.strip() for part in str(jid or "").strip().split(","))


def load_excluded_jids(paths: list[pathlib.Path], optional: set[pathlib.Path] | None = None) -> set[str]:
    """
    Load JIDs removed by the Judicial Yuan. Accepts JSON Lines with a "jid" field
    (tombstones.jsonl / deletion_log.jsonl from process_deletions.py) or plain text, one JID per line.
    A missing file is an error unless it is listed in `optional` (the default tombstones.jsonl);
    a malformed line or a line without a valid 6-part JID is always an error, so the removal
    list is never silently incomplete.
    """
    optional = optional or set()
    out: set[str] = set()
    for p in paths:
        if not p.is_file():
            if p in optional:
                continue
            raise FileNotFoundError(f"Removed-JID list not found: {p}")
        for lineno, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("{"):
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{p}:{lineno}: invalid JSON ({exc.msg})") from exc
                jid = obj.get("jid", "") if isinstance(obj, dict) else ""
            else:
                jid = line
            jid = normalize_jid(jid)
            parts = jid.split(",")
            if len(parts) not in (5, 6) or not all(parts[:5]):
                raise ValueError(f"{p}:{lineno}: no valid JID (5 or 6 comma-separated parts)")
            out.add(jid)
    return out


def excluded_digest(excluded: set[str]) -> str:
    return hashlib.sha256("\n".join(sorted(excluded)).encode("utf-8")).hexdigest()


def parse_jdate(raw: str) -> str | None:
    s = re.sub(r"\D", "", str(raw or ""))
    if len(s) != 8:
        return None
    try:
        datetime.strptime(s, "%Y%m%d")
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    except ValueError:
        return None


def parse_int_safe(val: object) -> int | None:
    s = re.sub(r"\D", "", str(val or ""))
    return int(s) if s else None


def extract_disposition_snippet(jfull: str, max_len: int = 200) -> str:
    """Text after the 主文 heading up to the next section heading (or max_len chars).
    Returns "" when the document has no 主文 heading (e.g. 支付命令)."""
    if not jfull:
        return ""
    head = DISPOSITION_HEAD_RE.search(jfull[:8000])
    if not head:
        return ""
    body = jfull[head.end(): head.end() + 3000]
    end = DISPOSITION_END_RE.search(body)
    if end:
        body = body[: end.start()]
    return re.sub(r"\s+", " ", body).strip()[:max_len]


KIND_TO_TYPE = {"民事": "V", "刑事": "M", "行政": "A"}
ADMIN_COURTS = {"TPA", "TPB", "TCB", "KSB"}


def make_case_key(court_type: str, jyear: object, jcase: str, jno: object) -> str:
    """Case key shared by judgments and citation_edges, e.g. 'TPSV-112-台上-1663'.
    Includes the case-type letter: civil and criminal Supreme Court judgments can share
    the same year/word/number."""
    return f"{court_type}-{int(jyear)}-{jcase}-{int(jno)}"


LINE_BREAK_RE = re.compile(r"[ \t\u3000]*\r?\n[ \t\u3000]*")


def flatten_text(jfull: str) -> str:
    """JFULL is hard-wrapped at a fixed width, so line breaks fall inside words
    ("民\r\n事訴訟法", "台上\r\n字第1663號"). Remove them before extracting names and dockets."""
    return LINE_BREAK_RE.sub("", jfull or "")


_TAI_PLACES = ("台灣", "台北", "台中", "台南", "台東")


def normalize_court_names(text: str) -> str:
    """Older judgments write 台 for 臺 in court names ("台灣高等法院台南分院"). The docket word
    (台上, 台抗) is left untouched because only place names are replaced."""
    for place in _TAI_PLACES:
        text = text.replace(place, "臺" + place[1])
    return text


def extract_citation_edges(source_jid: str, source_pkg: str, jfull: str) -> list[tuple]:
    """
    Extract (source_jid, source_pkg, target_case_key, target_jid, stance, occurrence_count,
    target_type_inferred). The case-type letter comes from 民事/刑事/行政 after the docket,
    an administrative court, or (when absent) the citing judgment's own type, in which case
    target_type_inferred is True.
    """
    if not jfull:
        return []
    src_prefix = source_jid.split(",")[0].upper()
    src_type = src_prefix[3:4] or "V"
    counts: Counter[tuple[str, bool]] = Counter()
    for m in CASE_CITATION_RE.finditer(normalize_court_names(flatten_text(jfull))):
        court = COURT_TO_PREFIX.get(m.group("court"))
        if not court:
            continue
        kind = m.group("kind") or ""
        ctype = next((t for k, t in KIND_TO_TYPE.items() if kind.startswith(k)), "")
        inferred = False
        if court in ADMIN_COURTS:
            ctype = "A"
        elif not ctype:
            ctype, inferred = src_type, True
        year = to_int(m.group("year"))
        if year is None:
            continue
        for num in m.group("nums").split("、"):
            n = to_int(num)
            if n is not None:
                counts[(make_case_key(court + ctype, year, m.group("word"), n), inferred)] += 1
    # A key seen both explicitly and inferred counts once, as explicit.
    merged: dict[str, list] = {}
    for (key, inferred), cnt in counts.items():
        cur = merged.setdefault(key, [0, True])
        cur[0] += cnt
        cur[1] = cur[1] and inferred
    return [(source_jid, source_pkg, key, None, "unknown", c, inf) for key, (c, inf) in merged.items()]


def clean_law_name(raw: str) -> str:
    law = raw.strip()
    if law.startswith("中華民國"):
        law = law[4:]
    markers = list(STATUTE_LEAD_MARKER_RE.finditer(law))
    if markers:
        law = law[markers[-1].end():]
    while len(law) > 2 and law[0] in STATUTE_LEAD_CHARS:
        law = law[1:]
    return law


ARTICLE_PARTS_RE = re.compile(r"^第(\d+)條(?:之(\d+))?(?:第(\d+)項)?(?:第(\d+)款)?$")


def split_article(article_no: str) -> tuple[int | None, int | None, int | None, int | None]:
    """'第184條之1第1項第2款' -> (184, 1, 1, 2), so analyses can group by article number."""
    m = ARTICLE_PARTS_RE.match(article_no.replace("條之", "條之"))
    if not m:
        return (None, None, None, None)
    return tuple(int(x) if x else None for x in m.groups())  # type: ignore[return-value]


def extract_statute_mentions(jid: str, source_pkg: str, jfull: str) -> list[tuple]:
    """Extract unique (jid, source_pkg, law_name, article_no, article, article_sub, paragraph, subparagraph)."""
    if not jfull:
        return []
    seen: set[tuple[str, str]] = set()
    rows: list[tuple] = []
    for m in STATUTE_RE.finditer(flatten_text(jfull)):
        law = clean_law_name(m.group("law"))
        if len(law) < 2 or law in STATUTE_PRONOUNS:
            continue
        for art in m.group("articles").split("、"):
            art_clean = _NUM_TOKEN_RE.sub(lambda t: str(to_int(t.group(0))), re.sub(r"\s+", "", art.strip()))
            if art_clean and (law, art_clean) not in seen:
                seen.add((law, art_clean))
                rows.append((jid, source_pkg, law, art_clean, *split_article(art_clean)))
    return rows


def load_manifest(manifest_path: pathlib.Path) -> dict:
    if manifest_path.is_file():
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"step1": {}, "step2": {}}


def save_manifest(manifest_path: pathlib.Path, manifest: dict) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)


def import_duckdb():
    try:
        import duckdb  # type: ignore

        return duckdb
    except ImportError as exc:
        raise RuntimeError("duckdb is not installed. Run `pip install duckdb` first.") from exc


def _sql_path(p: pathlib.Path) -> str:
    return p.as_posix().replace("'", "''")


def _iter_records(obj):
    """Yield (record, None) for each dict, or (None, reason) for anything else, so nothing is skipped silently."""
    if isinstance(obj, dict):
        yield obj, None
    elif isinstance(obj, list):
        if not obj:
            yield None, "empty list"
        for x in obj:
            yield (x, None) if isinstance(x, dict) else (None, f"list item is {type(x).__name__}")
    else:
        yield None, f"top-level {type(obj).__name__}"


def _load_json_file(path: pathlib.Path):
    """Read and parse one JSON file. Returns (data, None) or (None, error_name). Runs in worker threads."""
    try:
        return json.loads(path.read_bytes().decode("utf-8-sig")), None
    except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        return None, type(exc).__name__


def default_workers() -> int:
    # File reads are latency-bound (small files, antivirus scanning); threads overlap the waits.
    return min(32, (os.cpu_count() or 4) * 4)


FULLTEXT_COLUMNS = (
    "{'jid':'VARCHAR','source_pkg':'VARCHAR','change_date':'DATE','ingested_at':'TIMESTAMP',"
    "'jfull':'VARCHAR','jpdf':'VARCHAR','raw_jyear':'VARCHAR','raw_jcase':'VARCHAR',"
    "'raw_jno':'VARCHAR','raw_jdate':'VARCHAR','raw_jtitle':'VARCHAR','_seq':'BIGINT'}"
)


def run_step1_month(
    con,
    pkg: dict,
    parquet_dir: pathlib.Path,
    manifest: dict,
    force: bool = False,
    excluded_jids: set[str] | None = None,
    allow_errors: bool = False,
    temp_root: pathlib.Path | None = None,
    workers: int | None = None,
    manifest_path: pathlib.Path | None = None,
) -> bool:
    """Convert one monthly archive into judgments_fulltext/.../data.parquet."""
    pkg_year = pkg["pkg_year"]
    pkg_month = pkg["pkg_month"]
    source_pkg = pkg["source_pkg"]
    excluded_jids = excluded_jids or set()
    out_file = parquet_dir / "judgments_fulltext" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"

    digest = excluded_digest(excluded_jids)
    prev = manifest.get("step1", {}).get(pkg_month)
    if (
        not force
        and prev
        and prev.get("filename") == pkg["filename"]
        and prev.get("size_bytes") == pkg["size_bytes"]
        and out_file.is_file()
    ):
        if prev.get("excluded_digest") == digest:
            return False
        # Same archive, but the removal list changed: drop newly removed judgments from the
        # existing file instead of re-extracting the archive.
        return prune_fulltext_month(con, out_file, pkg_month, manifest, excluded_jids, digest, manifest_path)

    print(f"[Step 1] Extracting {pkg['filename']} -> {out_file} ...", flush=True)
    ingested_at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ")
    stats = Counter()
    error_samples: list[str] = []

    if temp_root is not None:
        temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"lexcite_step1_{pkg_month}_", dir=temp_root) as tmp:
        tmp_dir = pathlib.Path(tmp)
        extract_dir = tmp_dir / "x"
        extract_dir.mkdir()
        extract_archive(pkg["path"], extract_dir)

        ndjson = tmp_dir / "rows.ndjson"
        seq = 0
        files = sorted(p for p in extract_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".json")
        with ndjson.open("w", encoding="utf-8") as out, ThreadPoolExecutor(max_workers=workers or default_workers()) as pool:
            # map() keeps file order, so "last record wins" for in-package duplicates stays deterministic.
            for jf, (data, err) in zip(files, pool.map(_load_json_file, files, chunksize=64)):
                stats["json_files"] += 1
                if err:
                    stats["parse_errors"] += 1
                    if len(error_samples) < 5:
                        error_samples.append(f"{jf.relative_to(extract_dir)}: {err}")
                    continue
                for rec, bad in _iter_records(data):
                    if bad:
                        stats["invalid_records"] += 1
                        if len(error_samples) < 5:
                            error_samples.append(f"{jf.relative_to(extract_dir)}: {bad}")
                        continue
                    jid = normalize_jid(rec.get("JID") or "")
                    if not jid:
                        stats["missing_jid"] += 1
                        if len(error_samples) < 5:
                            error_samples.append(f"{jf.relative_to(extract_dir)}: missing JID")
                        continue
                    if jid in excluded_jids:
                        stats["excluded_removed"] += 1
                        continue
                    seq += 1
                    stats["records"] += 1
                    out.write(
                        json.dumps(
                            {
                                "jid": jid,
                                "source_pkg": source_pkg,
                                "change_date": pkg["pkg_date"],
                                "ingested_at": ingested_at,
                                "jfull": str(rec.get("JFULL") or ""),
                                "jpdf": str(rec.get("JPDF") or ""),
                                "raw_jyear": str(rec.get("JYEAR") or ""),
                                "raw_jcase": str(rec.get("JCASE") or ""),
                                "raw_jno": str(rec.get("JNO") or ""),
                                "raw_jdate": str(rec.get("JDATE") or ""),
                                "raw_jtitle": str(rec.get("JTITLE") or ""),
                                "_seq": seq,
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

        problems = stats["parse_errors"] + stats["missing_jid"] + stats["invalid_records"]
        if stats["json_files"] == 0:
            raise RuntimeError(f"{pkg['filename']}: archive contains no .json files.")
        if stats["records"] + stats["excluded_removed"] == 0:
            raise RuntimeError(f"{pkg['filename']}: {stats['json_files']} json file(s) but no judgment records. Nothing written.")
        if problems and not allow_errors:
            raise RuntimeError(
                f"{pkg['filename']}: {stats['parse_errors']} unreadable JSON file(s), {stats['missing_jid']} record(s) "
                f"without JID, {stats['invalid_records']} non-object record(s) (samples: {error_samples}). "
                "Nothing written. Re-run with --allow-errors to skip them."
            )

        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_pq = out_file.with_suffix(".parquet.tmp")
        src = f"read_json('{_sql_path(ndjson)}', format='newline_delimited', columns={FULLTEXT_COLUMNS})"
        if stats["records"]:
            con.execute(
                f"""
                COPY (
                    SELECT * EXCLUDE (_seq) FROM {src}
                    QUALIFY ROW_NUMBER() OVER (PARTITION BY jid ORDER BY _seq DESC) = 1
                    ORDER BY jid
                ) TO '{_sql_path(tmp_pq)}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 10000)
                """
            )
        else:
            con.execute(
                f"""
                COPY (SELECT * EXCLUDE (_seq) FROM {src} LIMIT 0)
                TO '{_sql_path(tmp_pq)}' (FORMAT PARQUET, COMPRESSION ZSTD)
                """
            )
        written = con.execute(f"SELECT COUNT(*) FROM read_parquet('{_sql_path(tmp_pq)}')").fetchone()[0]
        tmp_pq.replace(out_file)

    manifest.setdefault("step1", {})[pkg_month] = {
        "filename": pkg["filename"],
        "size_bytes": pkg["size_bytes"],
        "source_pkg": source_pkg,
        "change_date": pkg["pkg_date"],
        "json_files": stats["json_files"],
        "records": stats["records"],
        "row_count": int(written),
        "dup_jids_in_package": stats["records"] - int(written),
        "excluded_removed": stats["excluded_removed"],
        "parse_errors": stats["parse_errors"],
        "missing_jid": stats["missing_jid"],
        "invalid_records": stats["invalid_records"],
        "error_samples": error_samples,
        "excluded_digest": digest,
        "build_id": uuid.uuid4().hex,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    print(
        f"  -> {written} rows ({stats['json_files']} json files, {stats['records'] - written} in-package duplicates, "
        f"{stats['excluded_removed']} removed judgments excluded, {problems} problems) for {pkg_month} ({source_pkg}).",
        flush=True,
    )
    return True


def prune_fulltext_month(
    con,
    out_file: pathlib.Path,
    pkg_month: str,
    manifest: dict,
    excluded_jids: set[str],
    digest: str,
    manifest_path: pathlib.Path | None = None,
) -> bool:
    """
    Rewrite one judgments_fulltext month without the given JIDs; gives the month a new build_id.
    When none of the JIDs is in the file (the usual case: a new tombstone touches one month),
    only the recorded digest is updated, so nothing is rewritten and Step 2 is not redone.
    """
    _load_excluded_table(con, excluded_jids)
    hits = int(
        con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{_sql_path(out_file)}', hive_partitioning=false) f JOIN _excluded x USING (jid)"
        ).fetchone()[0]
    )
    if hits == 0:
        manifest["step1"][pkg_month]["excluded_digest"] = digest
        return True  # manifest changed; data and build_id unchanged
    tmp = out_file.with_suffix(".parquet.tmp")
    con.execute(
        f"COPY (SELECT f.* FROM read_parquet('{_sql_path(out_file)}', hive_partitioning=false) f "
        "ANTI JOIN _excluded x USING (jid) ORDER BY jid) "
        f"TO '{_sql_path(tmp)}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 10000)"
    )
    before = int(manifest["step1"][pkg_month].get("row_count", 0))
    after = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_sql_path(tmp)}')").fetchone()[0])
    entry = manifest["step1"][pkg_month]
    # Record the new build_id and row count BEFORE the swap, but the new digest only AFTER it.
    # Interrupted before the swap: the old file still holds the removed JIDs and the digest
    # differs, so the next run prunes again. Interrupted after the swap: the next run finds no
    # hits and only updates the digest, while the new build_id makes Step 2 rebuild.
    entry.update(
        {
            "row_count": after,
            "excluded_removed": int(entry.get("excluded_removed", 0)) + (before - after),
            "build_id": uuid.uuid4().hex,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    if manifest_path is not None:
        save_manifest(manifest_path, manifest)
    tmp.replace(out_file)
    entry["excluded_digest"] = digest
    print(f"[Step 1] {pkg_month}: removal list changed, pruned {before - after} row(s).", flush=True)
    return True


def _load_excluded_table(con, excluded_jids: set[str]) -> None:
    """
    (Re)create TEMP TABLE _excluded. The digest of what was loaded is kept in a temp table on
    the same connection, so the reload is skipped only when this connection's own table was
    built from the same set.
    """
    digest = excluded_digest(excluded_jids)
    try:
        if con.execute("SELECT digest FROM _excluded_meta").fetchone() == (digest,):
            return
    except Exception:  # noqa: BLE001 - no meta table yet on this connection
        pass
    con.execute("CREATE OR REPLACE TEMP TABLE _excluded (jid VARCHAR)")
    if excluded_jids:
        con.execute("INSERT INTO _excluded SELECT unnest(?::VARCHAR[])", [sorted(excluded_jids)])
    con.execute("CREATE OR REPLACE TEMP TABLE _excluded_meta AS SELECT ? AS digest", [digest])


J_COLUMNS = (
    "{'jid':'VARCHAR','source_pkg':'VARCHAR','change_date':'DATE','ingested_at':'TIMESTAMP',"
    "'court_code':'VARCHAR','court_name':'VARCHAR','case_type':'VARCHAR','jyear':'INTEGER',"
    "'jcase':'VARCHAR','jno':'INTEGER','jdate':'DATE','jtitle':'VARCHAR','has_pdf':'BOOLEAN',"
    "'text_len':'INTEGER','disposition_snippet':'VARCHAR','case_key':'VARCHAR'}"
)
E_COLUMNS = (
    "{'source_jid':'VARCHAR','source_pkg':'VARCHAR','target_case_key':'VARCHAR',"
    "'target_jid':'VARCHAR','stance':'VARCHAR','occurrence_count':'INTEGER','target_type_inferred':'BOOLEAN'}"
)
S_COLUMNS = (
    "{'jid':'VARCHAR','source_pkg':'VARCHAR','law_name':'VARCHAR','article_no':'VARCHAR',"
    "'article':'INTEGER','article_sub':'INTEGER','paragraph':'INTEGER','subparagraph':'INTEGER'}"
)


def _write_ndjson_table(con, ndjson: pathlib.Path, columns: str, order_by: str, out: pathlib.Path, row_group: int) -> pathlib.Path:
    """Write to <out>.tmp and return the temp path; the caller swaps all tables together."""
    tmp = out.with_suffix(".parquet.tmp")
    src = f"read_json('{_sql_path(ndjson)}', format='newline_delimited', columns={columns})"
    con.execute(
        f"COPY (SELECT * FROM {src} ORDER BY {order_by}) TO '{_sql_path(tmp)}' "
        f"(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE {row_group})"
    )
    return tmp


def _derive_tables(
    con,
    ft_file: pathlib.Path,
    j_out: pathlib.Path,
    e_out: pathlib.Path,
    s_out: pathlib.Path,
    label: str,
    temp_root: pathlib.Path | None = None,
    batch_size: int = 2000,
) -> tuple[Counter, list[tuple[pathlib.Path, pathlib.Path]]]:
    """
    Derive judgments / citation_edges / statute_mentions rows from one full-text file.
    Writes the three outputs as <out>.parquet.tmp and returns (counts, [(tmp, out), ...]);
    the caller swaps them in after updating its manifest.
    """
    counts = Counter()
    if temp_root is not None:
        temp_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"lexcite_step2_{label}_", dir=temp_root) as tmp:
        tmp_dir = pathlib.Path(tmp)
        j_nd, e_nd, s_nd = tmp_dir / "j.ndjson", tmp_dir / "e.ndjson", tmp_dir / "s.ndjson"
        cur = con.execute(
            f"""
            SELECT jid, source_pkg, CAST(change_date AS VARCHAR), CAST(ingested_at AS VARCHAR), jfull, jpdf,
                   raw_jyear, raw_jcase, raw_jno, raw_jdate, raw_jtitle
            FROM read_parquet('{_sql_path(ft_file)}')
            """
        )
        with j_nd.open("w", encoding="utf-8") as jf, e_nd.open("w", encoding="utf-8") as ef, s_nd.open(
            "w", encoding="utf-8"
        ) as sf:
            while True:
                batch = cur.fetchmany(batch_size)
                if not batch:
                    break
                for rec in batch:
                    jid, source_pkg, change_date, ingested_at, jfull, jpdf, r_year, r_case, r_no, r_date, r_title = rec
                    jfull = jfull or ""
                    parts = jid.split(",")
                    prefix = parts[0].upper() if parts else ""
                    court_code = prefix[:3]
                    row = {
                        "jid": jid,
                        "source_pkg": source_pkg,
                        "change_date": change_date,
                        "ingested_at": ingested_at,
                        "court_code": court_code,
                        "court_name": COURT_PREFIX_MAP.get(court_code, court_code),
                        "case_type": CASE_TYPE_MAP.get(prefix[3:4], "其他") if len(prefix) >= 4 else "其他",
                        "jyear": parse_int_safe(r_year or (parts[1] if len(parts) > 1 else "")),
                        "jcase": str(r_case or (parts[2] if len(parts) > 2 else "")),
                        "jno": parse_int_safe(r_no or (parts[3] if len(parts) > 3 else "")),
                        "jdate": parse_jdate(r_date or (parts[4] if len(parts) > 4 else "")),
                        "jtitle": str(r_title or ""),
                        "has_pdf": bool((jpdf or "").strip()),
                        "text_len": len(jfull),
                        "disposition_snippet": extract_disposition_snippet(jfull),
                    }
                    row["case_key"] = (
                        make_case_key(prefix[:4], row["jyear"], row["jcase"], row["jno"])
                        if len(prefix) >= 4 and row["jyear"] is not None and row["jno"] is not None and row["jcase"]
                        else None
                    )
                    jf.write(json.dumps(row, ensure_ascii=False) + "\n")
                    counts["j"] += 1
                    for e in extract_citation_edges(jid, source_pkg, jfull):
                        ef.write(
                            json.dumps(
                                dict(zip(("source_jid", "source_pkg", "target_case_key", "target_jid", "stance", "occurrence_count", "target_type_inferred"), e)),
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                        counts["e"] += 1
                    for s in extract_statute_mentions(jid, source_pkg, jfull):
                        sf.write(
                            json.dumps(
                                dict(zip(("jid", "source_pkg", "law_name", "article_no", "article", "article_sub", "paragraph", "subparagraph"), s)),
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                        counts["s"] += 1

        for p in (j_out, e_out, s_out):
            p.parent.mkdir(parents=True, exist_ok=True)
        tmps = [
            (_write_ndjson_table(con, j_nd, J_COLUMNS, "jid", j_out, 50000), j_out),
            (_write_ndjson_table(con, e_nd, E_COLUMNS, "source_jid, target_case_key", e_out, 50000), e_out),
            (_write_ndjson_table(con, s_nd, S_COLUMNS, "jid, law_name, article_no", s_out, 50000), s_out),
        ]
    return counts, tmps


def run_step2_month(
    con,
    pkg_year: str,
    pkg_month: str,
    parquet_dir: pathlib.Path,
    extractor_version: str,
    manifest: dict,
    force: bool = False,
    temp_root: pathlib.Path | None = None,
    batch_size: int = 2000,
    manifest_path: pathlib.Path | None = None,
) -> bool:
    """Derive judgments, citation_edges, and statute_mentions for one pkg_month."""
    ft_file = parquet_dir / "judgments_fulltext" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"
    if not ft_file.is_file():
        return False

    def out_path(table: str) -> pathlib.Path:
        return (
            parquet_dir / table / f"extractor_version={extractor_version}"
            / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"
        )

    j_out, e_out, s_out = out_path("judgments"), out_path("citation_edges"), out_path("statute_mentions")

    step1_info = manifest.get("step1", {}).get(pkg_month, {})
    prev2 = manifest.get("step2", {}).get(extractor_version, {}).get(pkg_month)
    if (
        not force
        and prev2
        and prev2.get("step1_build_id") is not None
        and prev2.get("step1_build_id") == step1_info.get("build_id")
        and j_out.is_file()
        and e_out.is_file()
        and s_out.is_file()
    ):
        return False

    print(f"[Step 2:{extractor_version}] Deriving tables for {pkg_month} ...", flush=True)
    counts, tmps = _derive_tables(con, ft_file, j_out, e_out, s_out, pkg_month, temp_root, batch_size)
    # All three tables are fully written before any is swapped in. The month is marked
    # incomplete in the manifest during the swap, so an interruption forces a rebuild.
    manifest.setdefault("step2", {}).setdefault(extractor_version, {}).pop(pkg_month, None)
    if manifest_path is not None:
        save_manifest(manifest_path, manifest)
    for tmp, out in tmps:
        tmp.replace(out)

    manifest.setdefault("step2", {}).setdefault(extractor_version, {})[pkg_month] = {
        "source_pkg": step1_info.get("source_pkg", pkg_month),
        "step1_build_id": step1_info.get("build_id"),
        "judgments_rows": counts["j"],
        "citation_edges_rows": counts["e"],
        "statute_mentions_rows": counts["s"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"  -> judgments={counts['j']}, citation_edges={counts['e']}, statute_mentions={counts['s']}", flush=True)
    return True


def _utc_naive(stamp) -> str | None:
    """ISO time with offset (daily_sync's fetched_at, CST) -> naive UTC, like Step 1's ingested_at."""
    try:
        t = datetime.fromisoformat(str(stamp))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc).replace(tzinfo=None)
    return t.isoformat(sep=" ")


def ingest_daily(
    con,
    sync_dir: pathlib.Path,
    parquet_dir: pathlib.Path,
    extractor_version: str,
    manifest: dict,
    excluded_jids: set[str] | None = None,
    allow_errors: bool = False,
    force: bool = False,
    temp_root: pathlib.Path | None = None,
    manifest_path: pathlib.Path | None = None,
) -> int:
    """
    Item 17-2: merge nightly sync files (Drive LexCite/sync/daily/jlist-*.jsonl.gz, written by
    daily_sync.py) into the store. Each input file becomes, per change_date month,
      judgments_fulltext/pkg_year=Y/pkg_month=M/daily-<stem>.parquet
    plus the three derived tables under the same name. Monthly data.parquet files are never
    touched; judgments_latest picks the newest version by change_date, then ingested_at
    (= the record's fetched_at). A file is rebuilt from its source when the removal list
    changes or the extractor version has no derived tables for it yet. Returns files processed.
    """
    excluded_jids = excluded_jids or set()
    digest = excluded_digest(excluded_jids)
    done = 0
    sources = sorted((sync_dir / "daily").glob("jlist-*.jsonl.gz")) if sync_dir else []
    book = manifest.setdefault("daily", {})
    for src in sources:
        stem = src.name[: -len(".jsonl.gz")]
        prev = book.get(src.name)

        def outputs(month: str) -> dict[str, pathlib.Path]:
            def path(table: str, versioned: bool) -> pathlib.Path:
                base = parquet_dir / table
                if versioned:
                    base = base / f"extractor_version={extractor_version}"
                return base / f"pkg_year={month[:4]}" / f"pkg_month={month}" / f"daily-{stem}.parquet"

            return {
                "ft": path("judgments_fulltext", False),
                "j": path("judgments", True),
                "e": path("citation_edges", True),
                "s": path("statute_mentions", True),
            }

        unchanged = (
            not force
            and prev
            and prev.get("size_bytes") == src.stat().st_size
            and extractor_version in prev.get("derived", {})
            and all(p.is_file() for m in prev.get("months", []) for p in outputs(m).values())
        )
        if unchanged and prev.get("excluded_digest") != digest:
            # Removal list changed: rebuild only if this file holds one of the removed JIDs.
            _load_excluded_table(con, excluded_jids)
            files = [outputs(m)["ft"] for m in prev.get("months", [])]
            hits = sum(
                int(con.execute(
                    f"SELECT COUNT(*) FROM read_parquet('{_sql_path(f)}', hive_partitioning=false) t JOIN _excluded x USING (jid)"
                ).fetchone()[0])
                for f in files
            )
            if hits == 0:
                prev["excluded_digest"] = digest
                if manifest_path is not None:
                    save_manifest(manifest_path, manifest)
                continue
        elif unchanged:
            continue

        print(f"[Daily] {src.name} ...", flush=True)
        stats = Counter()
        samples: list[str] = []
        by_month: dict[str, list[dict]] = {}
        try:
            lines = gzip.decompress(src.read_bytes()).decode("utf-8").splitlines()
        except (OSError, EOFError, UnicodeDecodeError) as exc:
            raise RuntimeError(f"{src.name}: unreadable ({type(exc).__name__}); Drive may still be syncing.") from exc
        for n, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                jid = normalize_jid(rec.get("JID") or "")
                change_date = str(rec.get("change_date") or "")
                datetime.strptime(change_date, "%Y-%m-%d")
                if len(jid.split(",")) != 6:
                    raise ValueError("no 6-part JID")
            except (ValueError, AttributeError, TypeError) as exc:
                stats["invalid_records"] += 1
                if len(samples) < 5:
                    samples.append(f"line {n}: {type(exc).__name__}")
                continue
            if jid in excluded_jids:
                stats["excluded_removed"] += 1
                continue
            stats["records"] += 1
            month = change_date[:7].replace("-", "")
            by_month.setdefault(month, []).append(
                {
                    "jid": jid,
                    "source_pkg": stem,
                    "change_date": change_date,
                    "ingested_at": _utc_naive(rec.get("fetched_at")),
                    "jfull": rec.get("JFULL") or "",
                    "jpdf": rec.get("JPDF") or "",
                    "raw_jyear": rec.get("JYEAR"),
                    "raw_jcase": rec.get("JCASE"),
                    "raw_jno": rec.get("JNO"),
                    "raw_jdate": rec.get("JDATE"),
                    "raw_jtitle": rec.get("JTITLE"),
                    "_seq": n,
                }
            )
        if stats["invalid_records"] and not allow_errors:
            raise RuntimeError(f"{src.name}: {stats['invalid_records']} invalid record(s) {samples}. Re-run with --allow-errors to skip them.")

        # Forget the old version of this source first, so an interruption forces a rebuild.
        old_months = (prev or {}).get("months", [])
        book.pop(src.name, None)
        if manifest_path is not None:
            save_manifest(manifest_path, manifest)
        for m in old_months:
            if m not in by_month:
                for path in outputs(m).values():
                    path.unlink(missing_ok=True)

        derived_rows = Counter()
        if temp_root is not None:
            temp_root.mkdir(parents=True, exist_ok=True)
        for month, rows in sorted(by_month.items()):
            out = outputs(month)
            out["ft"].parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="lexcite_daily_", dir=temp_root) as tmp:
                nd = pathlib.Path(tmp) / "ft.ndjson"
                nd.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
                ft_tmp = out["ft"].with_suffix(".parquet.tmp")
                con.execute(
                    f"""
                    COPY (
                        SELECT * EXCLUDE (_seq)
                        FROM read_json('{_sql_path(nd)}', format='newline_delimited', columns={FULLTEXT_COLUMNS})
                        QUALIFY ROW_NUMBER() OVER (PARTITION BY jid ORDER BY _seq DESC) = 1
                        ORDER BY jid
                    ) TO '{_sql_path(ft_tmp)}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 10000)
                    """
                )
                ft_tmp.replace(out["ft"])
            counts, tmps = _derive_tables(con, out["ft"], out["j"], out["e"], out["s"], f"daily_{month}", temp_root)
            for tmp_path, final in tmps:
                tmp_path.replace(final)
            derived_rows.update(counts)
            stats["rows"] += int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_sql_path(out['ft'])}')").fetchone()[0])

        book[src.name] = {
            "size_bytes": src.stat().st_size,
            "source_pkg": stem,
            "months": sorted(by_month),
            "records": stats["records"],
            "row_count": stats["rows"],
            "excluded_removed": stats["excluded_removed"],
            "invalid_records": stats["invalid_records"],
            "excluded_digest": digest,
            "derived": {extractor_version: {"judgments_rows": derived_rows["j"], "citation_edges_rows": derived_rows["e"],
                                            "statute_mentions_rows": derived_rows["s"]}},
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if manifest_path is not None:
            save_manifest(manifest_path, manifest)
        print(f"  -> {stats['rows']} rows in {len(by_month)} month(s), {stats['excluded_removed']} removed excluded", flush=True)
        done += 1
    return done


def verify_parquet_store(
    con,
    parquet_dir: pathlib.Path,
    extractor_version: str,
    manifest: dict | None = None,
    excluded_jids: set[str] | None = None,
) -> dict:
    """Create judgments_latest view and run count, duplicate, removal and court-code checks."""
    j_glob = _sql_path(parquet_dir / "judgments" / "**" / "*.parquet")
    ft_glob = _sql_path(parquet_dir / "judgments_fulltext" / "**" / "*.parquet")
    result: dict = {"extractor_version": extractor_version}

    ft_files = list((parquet_dir / "judgments_fulltext").glob("**/*.parquet"))
    by_file = (
        con.execute(
            f"SELECT CAST(pkg_month AS VARCHAR), parse_filename(filename), COUNT(*) "
            f"FROM read_parquet('{ft_glob}', hive_partitioning=true, filename=true) GROUP BY 1, 2"
        ).fetchall()
        if ft_files
        else []
    )
    # Monthly-package rows (data.parquet) are checked against Step 1; nightly files separately.
    ft_by_month = {m: n for m, f, n in by_file if f == "data.parquet"}
    result["fulltext_rows"] = int(sum(n for _, _, n in by_file))
    # One source can span several months (same file name in each partition): sum every group.
    result["daily_fulltext_rows"] = int(sum(n for _, f, n in by_file if f.startswith("daily-")))

    # Per-month row counts must equal what Step 1 recorded in the manifest.
    if manifest is not None:
        mismatches = []
        for month, info in sorted(manifest.get("step1", {}).items()):
            got = int(ft_by_month.get(month, 0))
            if got != int(info.get("row_count", -1)):
                mismatches.append({"pkg_month": month, "manifest": info.get("row_count"), "parquet": got})
        result["step1_months"] = len(manifest.get("step1", {}))
        result["row_count_mismatches"] = mismatches
        result["parse_errors_total"] = sum(int(i.get("parse_errors", 0)) for i in manifest.get("step1", {}).values())
        result["missing_jid_total"] = sum(int(i.get("missing_jid", 0)) for i in manifest.get("step1", {}).values())
        result["invalid_records_total"] = sum(int(i.get("invalid_records", 0)) for i in manifest.get("step1", {}).values())
        daily_book = manifest.get("daily", {})
        result["invalid_records_total"] += sum(int(i.get("invalid_records", 0)) for i in daily_book.values())
        expected_daily = sum(int(i.get("row_count", 0)) for i in daily_book.values())
        if expected_daily != result["daily_fulltext_rows"]:
            mismatches.append({"daily": True, "manifest": expected_daily, "parquet": result["daily_fulltext_rows"]})
        def daily_complete(info: dict) -> bool:
            if extractor_version not in info.get("derived", {}):
                return False
            name = f"daily-{info.get('source_pkg', '')}.parquet"
            return all(
                (parquet_dir / t / f"extractor_version={extractor_version}" / f"pkg_year={m[:4]}" / f"pkg_month={m}" / name).is_file()
                for m in info.get("months", [])
                for t in ("judgments", "citation_edges", "statute_mentions")
            )

        result["daily_missing_derived"] = sorted(name for name, info in daily_book.items() if not daily_complete(info))

        # Step 2 completeness is checked here, before any early return, so a store whose
        # derived tables were never built cannot pass. A month counts as derived only when the
        # manifest says so AND all three files exist.
        built = manifest.get("step1", {})
        derived = manifest.get("step2", {}).get(extractor_version, {})

        def derived_files_exist(month: str) -> bool:
            return all(
                (parquet_dir / t / f"extractor_version={extractor_version}" / f"pkg_year={month[:4]}" / f"pkg_month={month}" / "data.parquet").is_file()
                for t in ("judgments", "citation_edges", "statute_mentions")
            )

        result["months_missing_step2"] = sorted(m for m in built if m not in derived or not derived_files_exist(m))
        result["months_stale_step2"] = sorted(
            m for m, info in derived.items()
            if m in built and info.get("step1_build_id") != built[m].get("build_id")
        )

    # Removed judgments must not be present in ANY table: full text, every extractor version
    # of the derived tables, and the analysis layer.
    if excluded_jids:
        _load_excluded_table(con, excluded_jids)
        residue = {}
        checks = [
            ("judgments_fulltext", "jid"),
            ("judgments", "jid"),
            ("citation_edges", "source_jid"),
            ("statute_mentions", "jid"),
        ]
        for table, col in checks:
            files = list((parquet_dir / table).glob("**/*.parquet"))
            if files:
                g = _sql_path(parquet_dir / table / "**" / "*.parquet")
                residue[table] = int(
                    con.execute(
                        f"SELECT COUNT(*) FROM read_parquet('{g}', hive_partitioning=false) t JOIN _excluded x ON t.{col} = x.jid"
                    ).fetchone()[0]
                )
        for f in sorted((parquet_dir / "analysis").glob("extractor_version=*/*.parquet")):
            col = "source_jid" if f.stem.startswith("citation_edges") else "jid"
            residue[f.relative_to(parquet_dir).as_posix()] = int(
                con.execute(
                    f"SELECT COUNT(*) FROM read_parquet('{_sql_path(f)}', hive_partitioning=false) t JOIN _excluded x ON t.{col} = x.jid"
                ).fetchone()[0]
            )
        result["removed_jids_present"] = residue

    if not list((parquet_dir / "judgments").glob(f"extractor_version={extractor_version}/**/*.parquet")):
        result["judgments_rows"] = 0
        return _finish_verify(result)

    con.execute(
        f"""
        CREATE OR REPLACE VIEW judgments_latest AS
        SELECT *
        FROM read_parquet('{j_glob}', hive_partitioning=true)
        WHERE extractor_version = '{extractor_version}'
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY jid
            ORDER BY change_date DESC, ingested_at DESC
        ) = 1
        """
    )
    base = f"read_parquet('{j_glob}', hive_partitioning=true) WHERE extractor_version = '{extractor_version}'"
    result["judgments_rows"] = int(con.execute(f"SELECT COUNT(*) FROM {base}").fetchone()[0])
    result["judgments_latest_rows"] = int(con.execute("SELECT COUNT(*) FROM judgments_latest").fetchone()[0])
    dup_jids, extra_rows = con.execute(
        f"SELECT COUNT(*), COALESCE(SUM(n) - COUNT(*), 0) FROM (SELECT jid, COUNT(*) AS n FROM {base} GROUP BY jid HAVING n > 1)"
    ).fetchone()
    result["dup_jids"] = int(dup_jids)
    result["extra_rows"] = int(extra_rows)
    result["unknown_court_codes"] = [
        {"court_code": c, "rows": int(n)}
        for c, n in con.execute(
            f"SELECT court_code, COUNT(*) FROM {base} AND court_name = court_code GROUP BY 1 ORDER BY 2 DESC LIMIT 50"
        ).fetchall()
    ]
    result["unknown_case_type_rows"] = int(
        con.execute(f"SELECT COUNT(*) FROM {base} AND case_type = '其他'").fetchone()[0]
    )
    return _finish_verify(result)


def _finish_verify(result: dict) -> dict:
    """Collect blocking problems; main() exits non-zero when any is present."""
    problems = []
    if result.get("row_count_mismatches"):
        problems.append(f"{len(result['row_count_mismatches'])} month(s) with row-count mismatch")
    if result.get("parse_errors_total") or result.get("missing_jid_total") or result.get("invalid_records_total"):
        problems.append("JSON read errors recorded in manifest (built with --allow-errors)")
    residue = {k: v for k, v in (result.get("removed_jids_present") or {}).items() if v}
    if residue:
        problems.append(f"removed judgments still present: {residue}")
    if result.get("daily_missing_derived"):
        problems.append(f"{len(result['daily_missing_derived'])} nightly file(s) without derived tables")
    if result.get("months_missing_step2"):
        problems.append(f"{len(result['months_missing_step2'])} month(s) without derived tables")
    if result.get("months_stale_step2"):
        problems.append(f"{len(result['months_stale_step2'])} month(s) with derived tables older than full text")
    result["problems"] = problems
    result["ok"] = not problems
    return result


LAW_PREFIX_TAGS = ("修正前", "修正後", "現行")
GENERIC_LAW_WORDS = {"法", "條例", "規則", "細則", "辦法", "標準", "通則", "準則", "憲法法"}
LAW_PRONOUN_ENDINGS = ("同法", "本法", "該法", "前法", "同條例", "本條例", "該條例", "同規則", "本規則", "同辦法", "本辦法")


def build_law_name_map(
    counts: dict[str, int], min_count: int = 50, min_prefix_laws: int = 3
) -> dict[str, tuple[str, str | None]]:
    """
    Map each raw law_name to (normalized law_name, amend_tag) using the corpus itself.
    Returns "" as the name for references such as "不受同法" (dropped from the analysis table).

    1. Frequent names (>= min_count, not a bare generic word) are candidate law names.
    2. A prefix that appears in front of >= min_prefix_laws DIFFERENT frequent names is sentence text,
       not part of a law name ("犯", "符合", "修正前"); it is stripped ("犯洗錢防制法" -> "洗錢防制法").
       A prefix seen before only one law is kept ("陸海空軍刑法" stays, 陸海空軍 only precedes 刑法).
    3. Rare names fall back to their longest frequent ending ("本件係就民事訴訟法" -> "民事訴訟法").
    """
    frequent = {n for n, c in counts.items() if c >= min_count and len(n) >= 2 and n not in GENERIC_LAW_WORDS}
    prefix_laws: dict[str, set[str]] = {}
    for name in counts:
        for i in range(1, len(name) - 1):
            if name[i:] in frequent:
                prefix_laws.setdefault(name[:i], set()).add(name[i:])
    function_prefixes = {p for p, laws in prefix_laws.items() if len(laws) >= min_prefix_laws} | set(LAW_PREFIX_TAGS)

    def norm(name: str, depth: int = 0) -> tuple[str, str | None]:
        if name.endswith(LAW_PRONOUN_ENDINGS) or name in GENERIC_LAW_WORDS:
            return "", None
        for i in range(1, len(name) - 1):  # longest frequent ending first
            suffix, prefix = name[i:], name[:i]
            if suffix in frequent and prefix in function_prefixes:
                tag = next((t for t in LAW_PREFIX_TAGS if prefix.endswith(t) or prefix.startswith(t)), None)
                inner, inner_tag = norm(suffix, depth + 1) if depth < 3 else (suffix, None)
                return inner, tag or inner_tag
        if name in frequent:
            return name, None
        for i in range(1, len(name) - 1):
            if name[i:] in frequent:
                return name[i:], None
        return name, None

    return {name: norm(name) for name in counts}


# Court name as written in the first line of a judgment. RE2 alternation is leftmost-first,
# so longer names come before their prefixes.
HEADER_COURT_RE = (
    "(最高行政法院|最高法院|(?:臺北|臺中|高雄)高等行政法院"
    "|臺灣高等法院(?:臺中|臺南|高雄|花蓮)分院|臺灣高等法院|福建高等法院金門分院"
    "|智慧財產(?:及商業)?法院|臺灣高雄少年及家事法院|(?:臺灣|福建)[^\\s，。、：]{2}地方法院"
    "|憲法法庭|懲戒法院|公務員懲戒委員會|司法院)"
)
HEADER_BRANCH_RE = "([\\x{4e00}-\\x{9fff}]{2}簡易庭|地方行政訴訟庭)"


def build_court_codes(
    con,
    parquet_dir: pathlib.Path,
    min_court_purity: float = 0.9,
    min_court_coverage: float = 0.3,
    min_court_evidence: int = 20,
    min_branch_evidence: int = 5,
    min_branch_rate: float = 0.01,
    min_branch_purity: float = 0.9,
) -> dict:
    """
    Derive a court-code table from the judgments themselves (no official table is published):
    for each 3-letter code, count the court name and the 簡易庭／地方行政訴訟庭 named in the first
    200 characters of every full text. A name is filled only when the evidence passes the
    thresholds; otherwise it stays NULL. Evidence counts are kept so every name can be checked.
    Writes analysis/court_codes.parquet and analysis/court_codes.csv.
    """
    ft_glob = _sql_path(parquet_dir / "judgments_fulltext" / "**" / "*.parquet")
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _hdr AS
        WITH h AS (
            SELECT upper(left(jid, 3)) AS court_code,
                   replace(replace(replace(replace(replace(
                       regexp_replace(left(jfull, 300), '\\s+', '', 'g'),
                       '台灣', '臺灣'), '台北', '臺北'), '台中', '臺中'), '台南', '臺南'), '台東', '臺東') AS t
            FROM read_parquet('{ft_glob}', hive_partitioning=false)
        )
        SELECT court_code,
               nullif(regexp_extract(t, '{HEADER_COURT_RE}', 1), '') AS court,
               -- "…地方法院簡易庭" names no branch; drop it so a named branch later in the line is found.
               nullif(regexp_extract(replace(t, '法院簡易庭', '法院'), '{HEADER_BRANCH_RE}', 1), '') AS branch
        FROM h
        """
    )
    totals = dict(con.execute("SELECT court_code, COUNT(*) FROM _hdr GROUP BY 1").fetchall())

    def top(col: str) -> dict:
        rows = con.execute(
            f"""
            SELECT court_code, {col}, n, total FROM (
                SELECT court_code, {col}, COUNT(*) AS n,
                       SUM(COUNT(*)) OVER (PARTITION BY court_code) AS total,
                       ROW_NUMBER() OVER (PARTITION BY court_code ORDER BY COUNT(*) DESC, {col}) AS rk
                FROM _hdr WHERE {col} IS NOT NULL GROUP BY court_code, {col}
            ) WHERE rk = 1
            """
        ).fetchall()
        return {r[0]: (r[1], int(r[2]), int(r[3])) for r in rows}

    courts, branches = top("court"), top("branch")
    rows = []
    for code in sorted(totals):
        n = int(totals[code])
        # Purity is measured among judgments whose first line names a court at all
        # (宣示判決筆錄 and similar records often do not).
        court, c_n, c_mentions = courts.get(code, (None, 0, 0))
        branch, b_n, b_mentions = branches.get(code, (None, 0, 0))
        court_ok = (
            court is not None
            and c_n >= min_court_evidence
            and c_n / c_mentions >= min_court_purity
            and c_n / n >= min_court_coverage
        )
        branch_ok = (
            branch is not None
            and b_n >= min_branch_evidence
            and b_n / n >= min_branch_rate
            and b_n / b_mentions >= min_branch_purity
        )
        derived = None
        if court_ok:
            derived = court + (branch if branch_ok else "")
        elif branch_ok and branch == "地方行政訴訟庭":
            derived = None  # the parent court is needed for an unambiguous name
        static = COURT_PREFIX_MAP.get(code)
        if static and derived:
            status = "static_confirmed" if derived.startswith(static) or static.startswith(court) else "static_conflict"
        elif static:
            status = "static_only"
        elif derived:
            status = "derived"
        else:
            status = "insufficient_evidence"
        rows.append(
            [code, static or derived, static, derived, court, c_n, round(c_n / max(c_mentions, 1), 4),
             branch if branch_ok else None, b_n, round(b_n / max(b_mentions, 1), 4), n, status]
        )
    # A derived name without its branch can equal another code's name (TYE and TYD both read
    # 臺灣桃園地方法院). The name is still true (the branch belongs to that court) but not unique:
    # mark it so analyses grouping by court_name know codes were merged.
    names = Counter(r[1] for r in rows if r[1])
    for r in rows:
        if r[-1] == "derived" and r[7] is None and names[r[1]] > 1:
            r[-1] = "derived_court_only"

    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE _court_codes (
            court_code VARCHAR, court_name VARCHAR, static_name VARCHAR, derived_name VARCHAR,
            header_court VARCHAR, court_evidence INTEGER, court_purity DOUBLE, header_branch VARCHAR,
            branch_evidence INTEGER, branch_purity DOUBLE, n_judgments BIGINT, status VARCHAR)
        """
    )
    if rows:
        con.executemany("INSERT INTO _court_codes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    out_dir = parquet_dir / "analysis"
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext, opts in (("parquet", "FORMAT PARQUET, COMPRESSION ZSTD"), ("csv", "FORMAT CSV, HEADER")):
        out = out_dir / f"court_codes.{ext}"
        tmp = out.with_name(out.name + ".tmp")
        con.execute(f"COPY (SELECT * FROM _court_codes ORDER BY court_code) TO '{_sql_path(tmp)}' ({opts})")
        tmp.replace(out)
    return dict(Counter(r[-1] for r in rows))


def materialize_latest(con, parquet_dir: pathlib.Path, extractor_version: str, law_min_count: int = 50) -> dict:
    """
    Write de-duplicated analysis tables (one row per jid, newest package wins) to
      analysis/extractor_version=<ver>/judgments_latest.parquet        (sorted by court_code, jdate)
      analysis/extractor_version=<ver>/citation_edges_latest.parquet   (edges of the latest version only)
      analysis/extractor_version=<ver>/statute_mentions_latest.parquet
    Analyses read these files directly instead of re-running the window function each query.
    """
    def glob(table: str) -> str:
        return _sql_path(parquet_dir / table / f"extractor_version={extractor_version}" / "**" / "*.parquet")

    out_dir = parquet_dir / "analysis" / f"extractor_version={extractor_version}"
    out_dir.mkdir(parents=True, exist_ok=True)
    court_code_status = build_court_codes(con, parquet_dir)
    con.execute(
        f"""
        CREATE OR REPLACE TEMP TABLE _latest_keys AS
        SELECT jid, source_pkg FROM read_parquet('{glob("judgments")}', hive_partitioning=false)
        QUALIFY ROW_NUMBER() OVER (PARTITION BY jid ORDER BY change_date DESC, ingested_at DESC) = 1
        """
    )
    targets = {
        "judgments_latest": (
            # Unknown codes carry the raw code as court_name; fill them from the derived code table.
            f"SELECT j.* REPLACE (CASE WHEN j.court_name = j.court_code THEN COALESCE(c.court_name, j.court_name) "
            "ELSE j.court_name END AS court_name) "
            f"FROM read_parquet('{glob('judgments')}', hive_partitioning=false) j "
            "JOIN _latest_keys k USING (jid, source_pkg) LEFT JOIN _court_codes c USING (court_code) "
            "ORDER BY court_code, jdate, jid",
            100000,
        ),
        "citation_edges_latest": (
            f"SELECT e.* FROM read_parquet('{glob('citation_edges')}', hive_partitioning=false) e "
            "JOIN _latest_keys k ON e.source_jid = k.jid AND e.source_pkg = k.source_pkg "
            "ORDER BY target_case_key, source_jid",
            200000,
        ),
        "statute_mentions_latest": (
            "SELECT s.jid, s.source_pkg, COALESCE(m.law_name, s.law_name) AS law_name, m.amend_tag, "
            "s.law_name AS law_name_raw, s.article_no, s.article, s.article_sub, s.paragraph, s.subparagraph "
            f"FROM read_parquet('{glob('statute_mentions')}', hive_partitioning=false) s "
            "JOIN _latest_keys k USING (jid, source_pkg) LEFT JOIN _law_map m ON m.law_name_raw = s.law_name "
            "WHERE COALESCE(m.law_name, s.law_name) NOT IN (SELECT name FROM _law_pronouns) "
            "AND COALESCE(m.law_name, s.law_name) <> '' "
            "ORDER BY law_name, article, jid",
            200000,
        ),
    }
    raw_counts = dict(
        con.execute(
            f"SELECT s.law_name, COUNT(*) FROM read_parquet('{glob('statute_mentions')}', hive_partitioning=false) s "
            "JOIN _latest_keys k USING (jid, source_pkg) GROUP BY 1"
        ).fetchall()
    )
    law_map = build_law_name_map(raw_counts, law_min_count)
    con.execute("CREATE OR REPLACE TEMP TABLE _law_map (law_name_raw VARCHAR, law_name VARCHAR, amend_tag VARCHAR)")
    if law_map:
        con.executemany("INSERT INTO _law_map VALUES (?, ?, ?)", [(k, v[0], v[1]) for k, v in law_map.items()])
    con.execute("CREATE OR REPLACE TEMP TABLE _law_pronouns (name VARCHAR)")
    con.executemany(
        "INSERT INTO _law_pronouns VALUES (?)",
        [(x,) for x in sorted(STATUTE_PRONOUNS | {"同條例", "本條例", "該條例", "同規則", "本規則", "同辦法", "本辦法"})],
    )
    counts = {}
    for name, (sql, rg) in targets.items():
        out = out_dir / f"{name}.parquet"
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY ({sql}) TO '{_sql_path(tmp)}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE {rg})")
        tmp.replace(out)
        counts[name] = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_sql_path(out)}')").fetchone()[0])
    counts["court_codes"] = court_code_status
    return counts


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description="LexCite local DuckDB + Parquet converter.")
    parser.add_argument("--archive-dir", type=pathlib.Path, default=None, help="Directory containing monthly .rar/.7z/.zip files.")
    parser.add_argument("--parquet-dir", type=pathlib.Path, default=None, help="Output Parquet root directory (outside the repo).")
    parser.add_argument("--temp-dir", type=pathlib.Path, default=None, help="Scratch directory for extraction (default: system temp).")
    parser.add_argument(
        "--step",
        choices=["1", "2", "daily", "all"],
        default="all",
        help="Which step(s) to run. all = monthly archives (1 and 2), then nightly sync files (daily).",
    )
    parser.add_argument(
        "--sync-dir",
        type=pathlib.Path,
        default=None,
        help="Nightly sync folder (default: <LEXCITE_ARCHIVE_DIR>/sync). Its tombstones/*.jsonl are always "
        "added to the removal list; its daily/*.jsonl.gz are merged by --step daily/all.",
    )
    parser.add_argument(
        "--max-hours",
        type=float,
        default=0,
        help="Work in batches: start no new month once this time budget would be exceeded (e.g. 6). "
        "Re-run the same command to continue; finished months are skipped. Exit code 3 = batch ended, work remains.",
    )
    parser.add_argument("--extractor-version", default=DEFAULT_EXTRACTOR_VERSION, help="Step 2 extractor version (default: v1.0.0).")
    parser.add_argument("--months", nargs="*", default=[], help="Optional specific YYYYMM months to process.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of months to process (for testing).")
    parser.add_argument("--force", action="store_true", help="Re-process even if manifest matches.")
    parser.add_argument("--verify", action="store_true", help="Run count, duplicate, removal and court-code checks.")
    parser.add_argument("--list", action="store_true", help="Only list which archive would be used per month, then exit.")
    parser.add_argument(
        "--materialize-latest",
        action="store_true",
        help="Write de-duplicated analysis/extractor_version=<ver>/*_latest.parquet after conversion.",
    )
    parser.add_argument(
        "--exclude-jids-file",
        type=pathlib.Path,
        action="append",
        default=[],
        help="Extra removed-JID list (JSON Lines with 'jid' or one JID per line). <parquet-dir>/tombstones.jsonl is always read.",
    )
    parser.add_argument("--allow-errors", action="store_true", help="Skip unreadable JSON files instead of aborting the month.")
    parser.add_argument("--workers", type=int, default=0, help="Threads for reading JSON files (default: 4 x CPU, max 32).")
    parser.add_argument("--allow-unrecognized", action="store_true", help="Proceed even if some archive names are not recognized.")
    args = parser.parse_args()

    parquet_dir = resolve_parquet_dir(args.parquet_dir)
    manifest_path = parquet_dir / "synced_rar_manifest.json"
    manifest = load_manifest(manifest_path)
    default_tombstones = parquet_dir / "tombstones.jsonl"
    sync_dir = args.sync_dir
    if sync_dir is None:
        try:
            sync_dir = resolve_archive_dir(args.archive_dir) / "sync"
        except RuntimeError:
            sync_dir = None
    sync_tombstones = sorted((sync_dir / "tombstones").glob("*.jsonl")) if sync_dir else []
    excluded = load_excluded_jids(
        [default_tombstones, *sync_tombstones, *args.exclude_jids_file], optional={default_tombstones}
    )
    target_months = set(args.months)

    if args.step in ("1", "all") or args.list:
        archive_dir = resolve_archive_dir(args.archive_dir)
        pkgs, unrecognized = scan_archives(archive_dir)
        print(f"Archives: {len(pkgs)} month(s) recognized, {len(unrecognized)} archive name(s) NOT recognized.")
        for name in unrecognized[:20]:
            print(f"  ! unrecognized: {name}")
        if args.list:
            for p in pkgs:
                print(f"  {p['pkg_month']}  {p['filename']}  change_date={p['pkg_date']}  source_pkg={p['source_pkg']}")
            return 0
        if unrecognized and not args.allow_unrecognized:
            print("Refusing to run: fix the names above or pass --allow-unrecognized.", file=sys.stderr)
            return 2

    started = time.monotonic()
    budget = args.max_hours * 3600 if args.max_hours > 0 else None
    sec_per_byte: list[float] = []  # observed Step 1 speed in this run, for the next month's estimate
    remaining: list[str] = []

    def out_of_time(next_bytes: int = 0) -> bool:
        if budget is None:
            return False
        elapsed = time.monotonic() - started
        estimate = next_bytes * max(sec_per_byte) if (sec_per_byte and next_bytes) else 0
        return elapsed + estimate > budget

    duckdb = import_duckdb()
    con = duckdb.connect(":memory:")
    print(f"Removed judgments to exclude: {len(excluded)}")

    if args.step in ("1", "all"):
        if target_months:
            pkgs = [p for p in pkgs if p["pkg_month"] in target_months]
        if args.limit > 0:
            pkgs = pkgs[: args.limit]
        print(f"Found {len(pkgs)} monthly archive(s) to check for Step 1.")
        step1_months = {p["pkg_month"] for p in pkgs}
        for i, pkg in enumerate(pkgs):
            if out_of_time(pkg["size_bytes"]):
                remaining = [p["pkg_month"] for p in pkgs[i:]]
                break
            t0 = time.monotonic()
            if run_step1_month(
                con,
                pkg,
                parquet_dir,
                manifest,
                force=args.force,
                excluded_jids=excluded,
                allow_errors=args.allow_errors,
                temp_root=args.temp_dir,
                workers=args.workers or None,
                manifest_path=manifest_path,
            ):
                save_manifest(manifest_path, manifest)
                if pkg["size_bytes"] > 50_000_000:  # small archives are dominated by fixed overhead
                    sec_per_byte.append((time.monotonic() - t0) / pkg["size_bytes"])
            # Derive tables right away so a batch that stops early leaves every finished month complete.
            if args.step == "all" and run_step2_month(
                con, pkg["pkg_year"], pkg["pkg_month"], parquet_dir, args.extractor_version, manifest,
                force=args.force, temp_root=args.temp_dir, manifest_path=manifest_path,
            ):
                save_manifest(manifest_path, manifest)

    if args.step in ("2", "all"):
        ft_root = parquet_dir / "judgments_fulltext"
        month_dirs = sorted(ft_root.glob("pkg_year=*/pkg_month=*")) if ft_root.exists() else []
        pairs: list[tuple[str, str]] = []
        for md in month_dirs:
            y = md.parent.name.split("=", 1)[-1]
            m = md.name.split("=", 1)[-1]
            if target_months and m not in target_months:
                continue
            if args.step == "all" and (target_months or args.limit > 0) and m not in step1_months:
                continue  # with --months/--limit, Step 2 derives exactly the months Step 1 selected
            pairs.append((y, m))
        if args.limit > 0 and args.step == "2":
            pairs = pairs[: args.limit]
        print(f"Found {len(pairs)} month partition(s) to check for Step 2 ({args.extractor_version}).")
        for i, (y, m) in enumerate(pairs):
            if remaining:
                break
            if out_of_time():
                remaining = [mm for _, mm in pairs[i:]]
                break
            if run_step2_month(
                con, y, m, parquet_dir, args.extractor_version, manifest,
                force=args.force, temp_root=args.temp_dir, manifest_path=manifest_path,
            ):
                save_manifest(manifest_path, manifest)

    # Nightly sync files go after the monthly archives (only when no month is left, and not when
    # --months/--limit narrow an --step all run).
    if args.step == "daily" or (args.step == "all" and not remaining and not target_months and args.limit <= 0):
        if sync_dir is None or not (sync_dir / "daily").is_dir():
            print(f"No nightly sync folder ({sync_dir}); skipping daily files.")
        else:
            n = ingest_daily(
                con, sync_dir, parquet_dir, args.extractor_version, manifest,
                excluded_jids=excluded, allow_errors=args.allow_errors, force=args.force,
                temp_root=args.temp_dir, manifest_path=manifest_path,
            )
            print(f"Nightly sync files merged: {n}")

    if remaining:
        hours = (time.monotonic() - started) / 3600
        print(
            f"Batch time budget reached after {hours:.1f} h: {len(remaining)} month(s) left "
            f"({remaining[0]} … {remaining[-1]}). Run the same command again to continue. "
            "Analysis tables and verification run when no months are left.",
            flush=True,
        )
        con.close()
        return 3

    if args.materialize_latest:
        print("Materialized:", json.dumps(materialize_latest(con, parquet_dir, args.extractor_version), ensure_ascii=False))

    exit_code = 0
    if args.verify:
        stats = verify_parquet_store(con, parquet_dir, args.extractor_version, manifest=manifest, excluded_jids=excluded)
        print("Verify summary:", json.dumps(stats, ensure_ascii=False, indent=2))
        if not stats["ok"]:
            print("VERIFY FAILED: " + "; ".join(stats["problems"]), file=sys.stderr)
            exit_code = 1

    con.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
