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
  - Resumable via `synced_rar_manifest.json` in `PARQUET_DIR`.
  - Reads `LEXCITE_ARCHIVE_DIR` (fallback `RAR_DIR`, `DOWNLOAD_DIR`) and
    `LEXCITE_PARQUET_DIR` (fallback `PARQUET_DIR`).
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_EXTRACTOR_VERSION = "v1.0.0"
ARCHIVE_EXTS = (".rar", ".7z", ".zip")
PKG_NAME_RE = re.compile(r"^((19|20)\d{2})(\d{2})(?:[_-](Update\d+))?$", re.I)

COURT_PREFIX_MAP = {
    "TPS": "最高法院",
    "TPH": "臺灣高等法院",
    "TCH": "臺灣高等法院臺中分院",
    "TNH": "臺灣高等法院臺南分院",
    "KSH": "臺灣高等法院高雄分院",
    "HLH": "臺灣高等法院花蓮分院",
    "TPD": "臺灣臺北地方法院",
    "SLD": "臺灣士林地方法院",
    "PCD": "臺灣新北地方法院",
    "TYD": "臺灣桃園地方法院",
    "SCD": "臺灣新竹地方法院",
    "MLD": "臺灣苗栗地方法院",
    "TCD": "臺灣臺中地方法院",
    "NTD": "臺灣南投地方法院",
    "CHD": "臺灣彰化地方法院",
    "ULD": "臺灣雲林地方法院",
    "CYD": "臺灣嘉義地方法院",
    "TND": "臺灣臺南地方法院",
    "KSD": "臺灣橋頭地方法院",
    "CTD": "臺灣橋頭地方法院",
    "PTD": "臺灣屏東地方法院",
    "TTD": "臺灣臺東地方法院",
    "HLD": "臺灣花蓮地方法院",
    "ILD": "臺灣宜蘭地方法院",
    "KLD": "臺灣基隆地方法院",
    "PHD": "臺灣澎湖地方法院",
    "KMD": "福建金門地方法院",
    "LCD": "福建連江地方法院",
    "TPA": "臺北高等行政法院",
    "TCA": "臺中高等行政法院",
    "KSA": "高雄高等行政法院",
    "IPC": "智慧財產及商業法院",
    "TPP": "懲戒法院",
}

CASE_TYPE_MAP = {
    "V": "民事",
    "M": "刑事",
    "A": "行政",
    "P": "懲戒",
    "C": "憲法",
    "U": "家事",
}

COURT_TO_PREFIX = {
    "最高": "TPS",
    "臺灣高等法院": "TPH",
    "本院": "SELF",
    "原審": "LOWER",
    "原法院": "LOWER",
    "臺灣高等法院臺中分院": "TCH",
    "臺灣高等法院臺南分院": "TNH",
    "臺灣高等法院高雄分院": "KSH",
    "臺灣高等法院花蓮分院": "HLH",
    "臺灣臺北地方法院": "TPD",
    "臺灣士林地方法院": "SLD",
    "臺灣新北地方法院": "PCD",
    "臺灣桃園地方法院": "TYD",
    "臺灣新竹地方法院": "SCD",
    "臺灣苗栗地方法院": "MLD",
    "臺灣臺中地方法院": "TCD",
    "臺灣南投地方法院": "NTD",
    "臺灣彰化地方法院": "CHD",
    "臺灣雲林地方法院": "ULD",
    "臺灣嘉義地方法院": "CYD",
    "臺灣臺南地方法院": "TND",
    "臺灣橋頭地方法院": "CTD",
    "臺灣屏東地方法院": "PTD",
    "臺灣臺東地方法院": "TTD",
    "臺灣花蓮地方法院": "HLD",
    "臺灣宜蘭地方法院": "ILD",
    "臺灣基隆地方法院": "KLD",
    "臺灣澎湖地方法院": "PHD",
    "福建金門地方法院": "KMD",
    "福建連江地方法院": "LCD",
}

DISPOSITION_RE = re.compile(r"主\s*文\s*[\r\n]+([\s\S]{1,400}?)(?=\r?\n\s*(?:事\s*實|理\s*由|犯罪事實|中華民[國国]))")

CASE_CITATION_RE = re.compile(
    r"(?P<court>最高法院|臺灣高等法院(?:(?:臺中|臺南|高雄|花蓮)分院)?|臺灣[\u4e00-\u9fff]{2,3}地方法院|福建[\u4e00-\u9fff]{2}地方法院)?"
    r"(?P<year>\d{2,3})\s*年度?\s*(?P<word>[\u4e00-\u9fff]{1,6})字第\s*(?P<nums>[\d、]+)\s*號"
    r"(?P<kind>(?:民事|刑事|行政)?(?:判決|裁定|判例))?"
)

STATUTE_RE = re.compile(
    r"(?P<law>(?:中華民國)?(?:[\u4e00-\u9fff]{2,14}(?:法|條例|通則|規則|細則|準則|辦法|標準|憲法)))"
    r"\s*(?P<articles>第\s*\d+(?:\s*之\s*\d+)?\s*條(?:第\s*\d+\s*項)?(?:第\s*\d+\s*款)?(?:\s*、\s*第\s*\d+(?:\s*之\s*\d+)?\s*條(?:第\s*\d+\s*項)?(?:第\s*\d+\s*款)?)*)"
)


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


def parse_archive_package_info(filename: str) -> tuple[str, str, str, int] | None:
    """
    Parse archive filename into (pkg_year, pkg_month, source_pkg, update_num).
    Returns None if the filename is not a monthly archive (e.g. Delete-Infor).
    """
    p = pathlib.Path(filename)
    if p.suffix.lower() not in ARCHIVE_EXTS:
        return None
    if "delete" in p.stem.lower():
        return None
    m = PKG_NAME_RE.match(p.stem)
    if not m:
        return None
    year, _, month, upd = m.groups()
    pkg_month = f"{year}{month}"
    source_pkg = f"{pkg_month}_{upd}" if upd else pkg_month
    upd_num = int(re.sub(r"\D", "", upd)) if upd else 0
    return year, pkg_month, source_pkg, upd_num


def select_latest_archives(archive_dir: pathlib.Path) -> list[dict]:
    """Scan archive_dir and select the latest archive (highest UpdateN) per pkg_month."""
    by_month: dict[str, dict] = {}
    for p in sorted(archive_dir.iterdir()):
        if not p.is_file():
            continue
        info = parse_archive_package_info(p.name)
        if not info:
            continue
        pkg_year, pkg_month, source_pkg, upd_num = info
        prev = by_month.get(pkg_month)
        if prev is None or upd_num > prev["update_num"]:
            by_month[pkg_month] = {
                "path": p,
                "filename": p.name,
                "size_bytes": p.stat().st_size,
                "pkg_year": pkg_year,
                "pkg_month": pkg_month,
                "source_pkg": source_pkg,
                "update_num": upd_num,
            }
    return [by_month[k] for k in sorted(by_month.keys())]


def find_extractor() -> tuple[str, str]:
    """Find an archive extractor executable (7z, unrar, or unar)."""
    for exe in ("7z", "7zz", "unrar", "unar"):
        found = shutil.which(exe)
        if found:
            return exe, found
    if os.name == "nt":
        for win_path in (
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
        ):
            if os.path.isfile(win_path):
                return "7z", win_path
    raise RuntimeError("No archive extractor found. Install 7-Zip (7z), unrar, or unar.")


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
    if not jfull:
        return ""
    m = DISPOSITION_RE.search(jfull[:6000])
    if not m:
        return ""
    cleaned = re.sub(r"\s+", " ", m.group(1)).strip()
    return cleaned[:max_len]


def extract_citation_edges(source_jid: str, source_pkg: str, jfull: str) -> list[tuple]:
    """Extract (source_jid, source_pkg, target_case_key, target_jid, stance, occurrence_count)."""
    if not jfull:
        return []
    counts: Counter[str] = Counter()
    for m in CASE_CITATION_RE.finditer(jfull):
        court_raw = (m.group("court") or "").strip()
        if not court_raw:
            continue
        prefix = COURT_TO_PREFIX.get(court_raw)
        if not prefix:
            for k, v in COURT_TO_PREFIX.items():
                if k in court_raw:
                    prefix = v
                    break
        if not prefix or prefix in ("SELF", "LOWER"):
            continue
        year = m.group("year")
        word = m.group("word")
        for num in m.group("nums").split("、"):
            num = num.strip()
            if num:
                key = f"{prefix}-{year}-{word}-{num}"
                if key != source_jid:
                    counts[key] += 1
    return [(source_jid, source_pkg, key, None, "unknown", cnt) for key, cnt in counts.items()]


def extract_statute_mentions(jid: str, source_pkg: str, jfull: str) -> list[tuple]:
    """Extract unique (jid, source_pkg, law_name, article_no) tuples."""
    if not jfull:
        return []
    seen: set[tuple[str, str]] = set()
    rows: list[tuple] = []
    for m in STATUTE_RE.finditer(jfull):
        law = m.group("law").strip()
        if law.startswith("中華民國"):
            law = law[4:]
        law = re.sub(r"^(?:依|按|及|與|並|就|對|於|為|受|經|違反|觸犯|適用|修正前|現行)+", "", law)
        if not law or law in ("本法", "該法", "前開法", "同法"):
            continue
        for art in m.group("articles").split("、"):
            art_clean = re.sub(r"\s+", "", art.strip())
            if art_clean and (law, art_clean) not in seen:
                seen.add((law, art_clean))
                rows.append((jid, source_pkg, law, art_clean))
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
        raise RuntimeError(
            "duckdb is not installed. Run `pip install duckdb` first."
        ) from exc


def run_step1_month(
    con,
    pkg: dict,
    parquet_dir: pathlib.Path,
    manifest: dict,
    force: bool = False,
) -> bool:
    """Convert one monthly archive into judgments_fulltext/.../data.parquet."""
    pkg_year = pkg["pkg_year"]
    pkg_month = pkg["pkg_month"]
    source_pkg = pkg["source_pkg"]
    out_file = parquet_dir / "judgments_fulltext" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"

    prev = manifest.get("step1", {}).get(pkg_month)
    if (
        not force
        and prev
        and prev.get("filename") == pkg["filename"]
        and prev.get("size_bytes") == pkg["size_bytes"]
        and out_file.is_file()
    ):
        return False

    print(f"[Step 1] Extracting {pkg['filename']} -> {out_file} ...", flush=True)
    ingested_at = datetime.now(timezone.utc).replace(tzinfo=None)

    with tempfile.TemporaryDirectory(prefix=f"lexcite_step1_{pkg_month}_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        extract_archive(pkg["path"], tmp_dir)

        rows_by_jid: dict[str, tuple] = {}
        for jf in tmp_dir.rglob("*.json"):
            try:
                data = json.loads(jf.read_text(encoding="utf-8", errors="replace"))
            except (json.JSONDecodeError, OSError):
                continue
            jid = str(data.get("JID") or "").strip()
            if not jid:
                continue
            jdate_iso = parse_jdate(str(data.get("JDATE") or "")) or f"{pkg_year}-{pkg_month[4:6]}-01"
            rows_by_jid[jid] = (
                jid,
                source_pkg,
                jdate_iso,
                ingested_at,
                str(data.get("JFULL") or ""),
                str(data.get("JPDF") or ""),
                str(data.get("JYEAR") or ""),
                str(data.get("JCASE") or ""),
                str(data.get("JNO") or ""),
                str(data.get("JDATE") or ""),
                str(data.get("JTITLE") or ""),
            )

    rows = list(rows_by_jid.values())
    out_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_pq = out_file.with_suffix(".parquet.tmp")

    con.execute("DROP TABLE IF EXISTS _tmp_fulltext")
    con.execute(
        """
        CREATE TEMP TABLE _tmp_fulltext (
            jid VARCHAR,
            source_pkg VARCHAR,
            change_date DATE,
            ingested_at TIMESTAMP,
            jfull VARCHAR,
            jpdf VARCHAR,
            raw_jyear VARCHAR,
            raw_jcase VARCHAR,
            raw_jno VARCHAR,
            raw_jdate VARCHAR,
            raw_jtitle VARCHAR
        )
        """
    )
    if rows:
        con.executemany(
            "INSERT INTO _tmp_fulltext VALUES (?, ?, CAST(? AS DATE), ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    con.execute(
        f"""
        COPY (SELECT * FROM _tmp_fulltext ORDER BY jid)
        TO '{tmp_pq.as_posix()}'
        (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 10000)
        """
    )
    tmp_pq.replace(out_file)

    manifest.setdefault("step1", {})[pkg_month] = {
        "filename": pkg["filename"],
        "size_bytes": pkg["size_bytes"],
        "source_pkg": source_pkg,
        "row_count": len(rows),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"  -> Wrote {len(rows)} rows for {pkg_month} ({source_pkg}).", flush=True)
    return True


def run_step2_month(
    con,
    pkg_year: str,
    pkg_month: str,
    parquet_dir: pathlib.Path,
    extractor_version: str,
    manifest: dict,
    force: bool = False,
) -> bool:
    """Derive judgments, citation_edges, and statute_mentions for one pkg_month."""
    ft_file = parquet_dir / "judgments_fulltext" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"
    if not ft_file.is_file():
        return False

    j_out = parquet_dir / "judgments" / f"extractor_version={extractor_version}" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"
    e_out = parquet_dir / "citation_edges" / f"extractor_version={extractor_version}" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"
    s_out = parquet_dir / "statute_mentions" / f"extractor_version={extractor_version}" / f"pkg_year={pkg_year}" / f"pkg_month={pkg_month}" / "data.parquet"

    step1_info = manifest.get("step1", {}).get(pkg_month, {})
    step2_ver_map = manifest.get("step2", {}).get(extractor_version, {})
    prev2 = step2_ver_map.get(pkg_month)
    if (
        not force
        and prev2
        and prev2.get("source_pkg") == step1_info.get("source_pkg")
        and j_out.is_file()
        and e_out.is_file()
        and s_out.is_file()
    ):
        return False

    print(f"[Step 2:{extractor_version}] Deriving tables for {pkg_month} ...", flush=True)
    records = con.execute(
        f"""
        SELECT jid, source_pkg, change_date, ingested_at, jfull, jpdf,
               raw_jyear, raw_jcase, raw_jno, raw_jdate, raw_jtitle
        FROM read_parquet('{ft_file.as_posix()}')
        """
    ).fetchall()

    j_rows: list[tuple] = []
    e_rows: list[tuple] = []
    s_rows: list[tuple] = []

    for rec in records:
        jid, source_pkg, change_date, ingested_at, jfull, jpdf, r_year, r_case, r_no, r_date, r_title = rec
        parts = jid.split(",")
        prefix = parts[0].upper() if parts else ""
        court_code = prefix[:3]
        court_name = COURT_PREFIX_MAP.get(court_code, court_code)
        case_type = CASE_TYPE_MAP.get(prefix[3:4], "其他") if len(prefix) >= 4 else "其他"
        jyear = parse_int_safe(r_year or (parts[1] if len(parts) > 1 else ""))
        jcase = str(r_case or (parts[2] if len(parts) > 2 else ""))
        jno = parse_int_safe(r_no or (parts[3] if len(parts) > 3 else ""))
        jdate = parse_jdate(r_date or (parts[4] if len(parts) > 4 else ""))
        jtitle = str(r_title or "")
        has_pdf = bool((jpdf or "").strip())
        text_len = len(jfull or "")
        disp = extract_disposition_snippet(jfull or "")

        j_rows.append(
            (
                jid,
                source_pkg,
                change_date,
                ingested_at,
                court_code,
                court_name,
                case_type,
                jyear,
                jcase,
                jno,
                jdate,
                jtitle,
                has_pdf,
                text_len,
                disp,
            )
        )
        e_rows.extend(extract_citation_edges(jid, source_pkg, jfull or ""))
        s_rows.extend(extract_statute_mentions(jid, source_pkg, jfull or ""))

    for p in (j_out, e_out, s_out):
        p.parent.mkdir(parents=True, exist_ok=True)

    # Write judgments
    con.execute("DROP TABLE IF EXISTS _tmp_j")
    con.execute(
        """
        CREATE TEMP TABLE _tmp_j (
            jid VARCHAR, source_pkg VARCHAR, change_date DATE, ingested_at TIMESTAMP,
            court_code VARCHAR, court_name VARCHAR, case_type VARCHAR,
            jyear INTEGER, jcase VARCHAR, jno INTEGER, jdate DATE,
            jtitle VARCHAR, has_pdf BOOLEAN, text_len INTEGER, disposition_snippet VARCHAR
        )
        """
    )
    if j_rows:
        con.executemany(
            "INSERT INTO _tmp_j VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CAST(? AS DATE), ?, ?, ?, ?)",
            j_rows,
        )
    j_tmp = j_out.with_suffix(".parquet.tmp")
    con.execute(f"COPY (SELECT * FROM _tmp_j ORDER BY jid) TO '{j_tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 50000)")
    j_tmp.replace(j_out)

    # Write citation_edges
    con.execute("DROP TABLE IF EXISTS _tmp_e")
    con.execute(
        """
        CREATE TEMP TABLE _tmp_e (
            source_jid VARCHAR, source_pkg VARCHAR, target_case_key VARCHAR,
            target_jid VARCHAR, stance VARCHAR, occurrence_count INTEGER
        )
        """
    )
    if e_rows:
        con.executemany("INSERT INTO _tmp_e VALUES (?, ?, ?, ?, ?, ?)", e_rows)
    e_tmp = e_out.with_suffix(".parquet.tmp")
    con.execute(f"COPY (SELECT * FROM _tmp_e ORDER BY source_jid, target_case_key) TO '{e_tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 50000)")
    e_tmp.replace(e_out)

    # Write statute_mentions
    con.execute("DROP TABLE IF EXISTS _tmp_s")
    con.execute(
        """
        CREATE TEMP TABLE _tmp_s (
            jid VARCHAR, source_pkg VARCHAR, law_name VARCHAR, article_no VARCHAR
        )
        """
    )
    if s_rows:
        con.executemany("INSERT INTO _tmp_s VALUES (?, ?, ?, ?)", s_rows)
    s_tmp = s_out.with_suffix(".parquet.tmp")
    con.execute(f"COPY (SELECT * FROM _tmp_s ORDER BY jid, law_name, article_no) TO '{s_tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 50000)")
    s_tmp.replace(s_out)

    manifest.setdefault("step2", {}).setdefault(extractor_version, {})[pkg_month] = {
        "source_pkg": step1_info.get("source_pkg", pkg_month),
        "judgments_rows": len(j_rows),
        "citation_edges_rows": len(e_rows),
        "statute_mentions_rows": len(s_rows),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"  -> judgments={len(j_rows)}, citation_edges={len(e_rows)}, statute_mentions={len(s_rows)}", flush=True)
    return True


def verify_parquet_store(con, parquet_dir: pathlib.Path, extractor_version: str) -> dict:
    """Create judgments_latest view and run row-count & cross-month duplicate checks."""
    j_glob = (parquet_dir / "judgments" / "**" / "*.parquet").as_posix()
    ft_glob = (parquet_dir / "judgments_fulltext" / "**" / "*.parquet").as_posix()

    ft_count = con.execute(f"SELECT COUNT(*) FROM read_parquet('{ft_glob}', hive_partitioning=true)").fetchone()[0]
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
    j_total = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{j_glob}', hive_partitioning=true) WHERE extractor_version = '{extractor_version}'"
    ).fetchone()[0]
    j_unique = con.execute("SELECT COUNT(*) FROM judgments_latest").fetchone()[0]
    dup_jids, extra_rows = con.execute(
        f"""
        SELECT COUNT(*) AS dup_jids, COALESCE(SUM(n) - COUNT(*), 0) AS extra_rows
        FROM (
            SELECT jid, COUNT(*) AS n
            FROM read_parquet('{j_glob}', hive_partitioning=true)
            WHERE extractor_version = '{extractor_version}'
            GROUP BY jid
            HAVING n > 1
        )
        """
    ).fetchone()
    return {
        "extractor_version": extractor_version,
        "fulltext_rows": int(ft_count),
        "judgments_rows": int(j_total),
        "judgments_latest_rows": int(j_unique),
        "dup_jids": int(dup_jids),
        "extra_rows": int(extra_rows),
    }


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description="LexCite local DuckDB + Parquet converter.")
    parser.add_argument("--archive-dir", type=pathlib.Path, default=None, help="Directory containing monthly .rar/.7z/.zip files.")
    parser.add_argument("--parquet-dir", type=pathlib.Path, default=None, help="Output Parquet root directory.")
    parser.add_argument("--step", choices=["1", "2", "all"], default="all", help="Which conversion step(s) to run.")
    parser.add_argument("--extractor-version", default=DEFAULT_EXTRACTOR_VERSION, help="Step 2 extractor version (default: v1.0.0).")
    parser.add_argument("--months", nargs="*", default=[], help="Optional specific YYYYMM months to process.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max number of months to process (for testing).")
    parser.add_argument("--force", action="store_true", help="Re-process even if manifest matches.")
    parser.add_argument("--verify", action="store_true", help="Run cross-month duplicate & count checks after conversion.")
    args = parser.parse_args()

    parquet_dir = resolve_parquet_dir(args.parquet_dir)
    manifest_path = parquet_dir / "synced_rar_manifest.json"
    manifest = load_manifest(manifest_path)

    duckdb = import_duckdb()
    con = duckdb.connect(":memory:")

    target_months = set(args.months)
    if args.step in ("1", "all"):
        archive_dir = resolve_archive_dir(args.archive_dir)
        pkgs = select_latest_archives(archive_dir)
        if target_months:
            pkgs = [p for p in pkgs if p["pkg_month"] in target_months]
        if args.limit > 0:
            pkgs = pkgs[: args.limit]
        print(f"Found {len(pkgs)} monthly archive(s) to check for Step 1.")
        for pkg in pkgs:
            if run_step1_month(con, pkg, parquet_dir, manifest, force=args.force):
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
            pairs.append((y, m))
        if args.limit > 0:
            pairs = pairs[: args.limit]
        print(f"Found {len(pairs)} month partition(s) to check for Step 2 ({args.extractor_version}).")
        for y, m in pairs:
            if run_step2_month(con, y, m, parquet_dir, args.extractor_version, manifest, force=args.force):
                save_manifest(manifest_path, manifest)

    if args.verify:
        stats = verify_parquet_store(con, parquet_dir, args.extractor_version)
        print("Verify summary:", json.dumps(stats, ensure_ascii=False, indent=2))

    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
