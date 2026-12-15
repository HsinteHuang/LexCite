#!/usr/bin/env python3
"""
LexCite Lightweight Yearly JID Index Builder.

Scans judicial judgment archives (.rar/.7z/.zip) WITHOUT decompressing file bodies
(via `lsar`, with `unrar`/`7z` fallbacks), extracts every 6-part official JID
(`COURT,JYEAR,JCASE,JNO,JDATE,SEQ`) from internal `.json` filenames, and writes
compact per-ROC-year gzipped index files (`<roc_year>.txt.gz`) + `manifest.json`.

Incremental by default: tracks already-indexed archive names & sizes in `manifest.json`
so subsequent runs only scan newly added archives.

Storage targets (`--storage`):
  - `auto` (default): uploads to Google Drive `jid_index/` subfolder when writable
    (requires `GDRIVE_OAUTH_JSON` or Shared Drive); if a Service Account hits
    `storageQuotaExceeded` on personal My Drive, automatically falls back to
    GitHub Release assets (tag `jid-index`) when `GH_TOKEN` & `GITHUB_REPOSITORY`
    are available.
  - `gdrive`: strictly upload to Google Drive `jid_index/` subfolder.
  - `github-release`: upload directly to GitHub Release tag `jid-index`.
  - `local`: write only to `--output-dir`.
"""

from __future__ import annotations

import argparse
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
from collections import defaultdict
from datetime import datetime, timezone

from opendata_sync import get_gdrive_credentials, load_local_env

ARCHIVE_EXTS = (".rar", ".7z", ".zip")
JID_RE = re.compile(
    r"^([A-Z0-9]{3,6}),(\d{1,3}),([^,\s/\\]{1,16}),(\d{1,8}),(\d{8}),(\d{1,4})$",
    re.I,
)
INDEX_SUBFOLDER_NAME = "jid_index"
DEFAULT_RELEASE_TAG = "jid-index"


def list_archive_entries(archive_path: pathlib.Path) -> list[str]:
    """List internal paths inside a .rar/.7z/.zip archive without extracting contents."""
    if shutil.which("lsar"):
        out = subprocess.check_output(
            ["lsar", str(archive_path)],
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return [line.strip() for line in out.splitlines() if line.strip()]

    if shutil.which("unrar") and archive_path.suffix.lower() == ".rar":
        out = subprocess.check_output(
            ["unrar", "lb", str(archive_path)],
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return [line.strip() for line in out.splitlines() if line.strip()]

    if shutil.which("7z"):
        out = subprocess.check_output(
            ["7z", "l", "-slt", str(archive_path)],
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        entries = []
        for line in out.splitlines():
            if line.startswith("Path = "):
                entries.append(line.split("Path = ", 1)[1].strip())
        return entries

    raise RuntimeError("No archive listing tool found (install `unar`/`lsar`, `unrar`, or `7z`).")


def extract_jids_from_entries(entries: list[str]) -> dict[str, set[str]]:
    """Parse 6-part JIDs from archive entry paths and group them by ROC year string."""
    by_year: dict[str, set[str]] = defaultdict(set)
    for raw in entries:
        cleaned = raw.replace("\\", "/").strip()
        if not cleaned.lower().endswith(".json"):
            continue
        stem = cleaned.rsplit("/", 1)[-1][:-5]  # strip ".json"
        m = JID_RE.match(stem)
        if not m:
            continue
        court_code = m.group(1).upper()
        year = str(int(m.group(2)))  # normalize leading zeros, e.g. "085" -> "85"
        word = m.group(3)
        num = m.group(4)
        jdate = m.group(5)
        seq = m.group(6)
        jid = f"{court_code},{year},{word},{num},{jdate},{seq}"
        by_year[year].add(jid)
    return by_year


def parse_gz_jids(raw_bytes: bytes) -> set[str]:
    if not raw_bytes:
        return set()
    text = gzip.decompress(raw_bytes).decode("utf-8", errors="replace")
    return {line.strip() for line in text.splitlines() if line.strip()}


def encode_gz_jids(jids: set[str]) -> bytes:
    body = ("\n".join(sorted(jids)) + "\n").encode("utf-8") if jids else b""
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        gz.write(body)
    return buf.getvalue()


# ---------- Google Drive helpers ----------


DRIVE_HTTP_TIMEOUT = 120  # seconds per socket operation


def build_drive_service(timeout: float = DRIVE_HTTP_TIMEOUT):
    """
    Drive v3 client with a socket timeout. Without one, httplib2 waits forever on a stalled
    connection: on 2026-12-16 the nightly sync stopped writing after 01:15 and never ended.
    """
    import httplib2
    from google_auth_httplib2 import AuthorizedHttp
    from googleapiclient.discovery import build

    creds = get_gdrive_credentials()
    http = AuthorizedHttp(creds, http=httplib2.Http(timeout=timeout))
    return build("drive", "v3", http=http, cache_discovery=False)


def list_drive_archives(drive_service, folder_id: str) -> list[dict]:
    archives: list[dict] = []
    page_token = None
    while True:
        resp = (
            drive_service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, size)",
                pageSize=1000,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        for f in resp.get("files", []):
            if f.get("name", "").lower().endswith(ARCHIVE_EXTS):
                archives.append(
                    {
                        "id": f["id"],
                        "name": f["name"],
                        "size": int(f.get("size") or 0),
                    }
                )
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    archives.sort(key=lambda x: x["name"])
    return archives


def download_drive_file(drive_service, file_id: str, dest_path: pathlib.Path) -> None:
    from googleapiclient.http import MediaIoBaseDownload

    req = drive_service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(dest_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, req, chunksize=16 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk(num_retries=3)


def download_drive_bytes(drive_service, file_id: str) -> bytes:
    from googleapiclient.http import MediaIoBaseDownload

    req = drive_service.files().get_media(fileId=file_id, supportsAllDrives=True)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, req, chunksize=8 * 1024 * 1024)
    done = False
    while not done:
        _, done = downloader.next_chunk(num_retries=3)
    return buf.getvalue()


def find_drive_subfolder(drive_service, parent_id: str, name: str) -> str | None:
    safe = name.replace("'", "\\'")
    q = (
        f"name = '{safe}' and '{parent_id}' in parents and "
        "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    resp = (
        drive_service.files()
        .list(q=q, fields="files(id, name)", supportsAllDrives=True, includeItemsFromAllDrives=True)
        .execute()
    )
    files = resp.get("files", [])
    return files[0]["id"] if files else None


def ensure_drive_subfolder(drive_service, parent_id: str, name: str) -> str:
    existing = find_drive_subfolder(drive_service, parent_id, name)
    if existing:
        return existing
    created = (
        drive_service.files()
        .create(
            body={
                "name": name,
                "mimeType": "application/vnd.google-apps.folder",
                "parents": [parent_id],
            },
            fields="id",
            supportsAllDrives=True,
        )
        .execute()
    )
    return created["id"]


def list_drive_index_files(drive_service, index_folder_id: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    page_token = None
    while True:
        resp = (
            drive_service.files()
            .list(
                q=f"'{index_folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name)",
                pageSize=1000,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        for f in resp.get("files", []):
            mapping[f["name"]] = f["id"]
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return mapping


def upsert_drive_bytes(
    drive_service,
    folder_id: str,
    existing_map: dict[str, str],
    filename: str,
    content: bytes,
    mimetype: str,
) -> str:
    from googleapiclient.http import MediaIoBaseUpload

    media = MediaIoBaseUpload(io.BytesIO(content), mimetype=mimetype, resumable=len(content) > 4 * 1024 * 1024)
    if filename in existing_map:
        file_id = existing_map[filename]
        drive_service.files().update(
            fileId=file_id,
            media_body=media,
            supportsAllDrives=True,
        ).execute()
        return file_id
    created = (
        drive_service.files()
        .create(
            body={"name": filename, "parents": [folder_id]},
            media_body=media,
            fields="id",
            supportsAllDrives=True,
        )
        .execute()
    )
    existing_map[filename] = created["id"]
    return created["id"]


# ---------- GitHub Release helpers (zero-secret fallback) ----------


def gh_release_available(repo: str) -> bool:
    return bool(repo and shutil.which("gh") and (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")))


def gh_release_download_asset(repo: str, tag: str, asset_name: str, dest_dir: pathlib.Path) -> pathlib.Path | None:
    if not gh_release_available(repo):
        return None
    dest = dest_dir / asset_name
    if dest.exists():
        dest.unlink()
    res = subprocess.run(
        ["gh", "release", "download", tag, "--repo", repo, "--pattern", asset_name, "--dir", str(dest_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and dest.exists():
        return dest
    return None


def gh_release_ensure(repo: str, tag: str) -> None:
    check = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo],
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode == 0:
        return
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            repo,
            "--title",
            "LexCite Yearly JID Index",
            "--notes",
            "Auto-generated lightweight per-year Judicial Yuan JID index (.txt.gz) for resolving citation URLs.",
        ],
        check=True,
    )


def gh_release_upload_files(repo: str, tag: str, file_paths: list[pathlib.Path]) -> None:
    if not file_paths:
        return
    gh_release_ensure(repo, tag)
    # Upload in batches to avoid command-line length issues
    batch_size = 15
    for i in range(0, len(file_paths), batch_size):
        batch = [str(p) for p in file_paths[i : i + batch_size]]
        subprocess.run(
            ["gh", "release", "upload", tag, "--repo", repo, "--clobber", *batch],
            check=True,
        )


# ---------- Main index builder ----------


def load_existing_manifest(
    drive_service,
    drive_index_folder_id: str | None,
    drive_index_files: dict[str, str],
    repo: str,
    release_tag: str,
    local_dir: pathlib.Path | None,
) -> dict:
    empty = {"version": 1, "indexed_archives": {}}
    if local_dir and (local_dir / "manifest.json").exists():
        try:
            return json.loads((local_dir / "manifest.json").read_text(encoding="utf-8"))
        except Exception:
            pass
    if drive_service and drive_index_folder_id and "manifest.json" in drive_index_files:
        try:
            raw = download_drive_bytes(drive_service, drive_index_files["manifest.json"])
            return json.loads(raw.decode("utf-8"))
        except Exception as exc:
            print(f"[WARN] Could not read manifest.json from Google Drive: {exc}")
    if gh_release_available(repo):
        with tempfile.TemporaryDirectory() as td:
            p = gh_release_download_asset(repo, release_tag, "manifest.json", pathlib.Path(td))
            if p:
                try:
                    return json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
    return empty


def load_existing_year_jids(
    year: str,
    drive_service,
    drive_index_folder_id: str | None,
    drive_index_files: dict[str, str],
    repo: str,
    release_tag: str,
    local_dir: pathlib.Path | None,
) -> set[str]:
    fname = f"{year}.txt.gz"
    if local_dir and (local_dir / fname).exists():
        return parse_gz_jids((local_dir / fname).read_bytes())
    if drive_service and drive_index_folder_id and fname in drive_index_files:
        try:
            return parse_gz_jids(download_drive_bytes(drive_service, drive_index_files[fname]))
        except Exception as exc:
            print(f"[WARN] Could not read {fname} from Google Drive: {exc}")
    if gh_release_available(repo):
        with tempfile.TemporaryDirectory() as td:
            p = gh_release_download_asset(repo, release_tag, fname, pathlib.Path(td))
            if p:
                return parse_gz_jids(p.read_bytes())
    return set()


def main() -> int:
    load_local_env()
    parser = argparse.ArgumentParser(description="Build lightweight per-ROC-year JID index from OpenData archives.")
    parser.add_argument("--local-rar-dir", default="", help="Optional local folder containing .rar archives")
    parser.add_argument("--output-dir", default="", help="Optional local output directory for generated index files")
    parser.add_argument(
        "--storage",
        choices=["auto", "gdrive", "github-release", "local"],
        default=os.environ.get("INDEX_STORAGE", "auto").strip().lower() or "auto",
        help="Where to upload generated index files (default: auto)",
    )
    parser.add_argument("--release-tag", default=DEFAULT_RELEASE_TAG, help="GitHub Release tag for fallback storage")
    parser.add_argument("--rebuild", action="store_true", help="Ignore existing manifest and rebuild full index")
    parser.add_argument("--max-archives", type=int, default=0, help="Optional limit on archives processed in this run")
    args = parser.parse_args()

    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    local_rar_dir = pathlib.Path(args.local_rar_dir).expanduser() if args.local_rar_dir else None
    out_dir = pathlib.Path(args.output_dir).expanduser() if args.output_dir else None

    drive_service = None
    drive_index_folder_id = None
    drive_index_files: dict[str, str] = {}

    if not local_rar_dir or args.storage in {"auto", "gdrive"}:
        if folder_id:
            drive_service = build_drive_service()
            drive_index_folder_id = find_drive_subfolder(drive_service, folder_id, INDEX_SUBFOLDER_NAME)
            if drive_index_folder_id:
                drive_index_files = list_drive_index_files(drive_service, drive_index_folder_id)

    if args.rebuild:
        manifest = {"version": 1, "indexed_archives": {}}
    else:
        manifest = load_existing_manifest(
            drive_service,
            drive_index_folder_id,
            drive_index_files,
            repo,
            args.release_tag,
            out_dir,
        )
    indexed_map: dict[str, dict] = manifest.setdefault("indexed_archives", {})

    if local_rar_dir:
        all_archives = [
            {"path": p, "name": p.name, "size": p.stat().st_size}
            for p in sorted(local_rar_dir.iterdir(), key=lambda x: x.name)
            if p.is_file() and p.name.lower().endswith(ARCHIVE_EXTS)
        ]
    else:
        if not drive_service or not folder_id:
            raise RuntimeError("Missing GDRIVE_FOLDER_ID or Google Drive credentials.")
        all_archives = list_drive_archives(drive_service, folder_id)

    pending = [
        a
        for a in all_archives
        if args.rebuild
        or a["name"] not in indexed_map
        or int(indexed_map[a["name"]].get("size") or 0) != a["size"]
    ]
    if args.max_archives > 0:
        pending = pending[: args.max_archives]

    print(
        f"Total archives found: {len(all_archives)} | "
        f"Already indexed: {len(all_archives) - len(pending)} | "
        f"Pending this run: {len(pending)}"
    )

    if not pending:
        print("All archives are already indexed. Nothing to update.")
        return 0

    new_jids_by_year: dict[str, set[str]] = defaultdict(set)
    processed_count = 0

    with tempfile.TemporaryDirectory() as tmp_raw:
        tmp_dir = pathlib.Path(tmp_raw)
        for idx, arc in enumerate(pending, 1):
            arc_name = arc["name"]
            size_mb = arc["size"] / (1024 * 1024)
            print(f"[{idx}/{len(pending)}] Scanning {arc_name} ({size_mb:.1f} MB)...", flush=True)
            if "path" in arc:
                arc_path = arc["path"]
                temp_downloaded = False
            else:
                arc_path = tmp_dir / arc_name
                download_drive_file(drive_service, arc["id"], arc_path)
                temp_downloaded = True

            try:
                entries = list_archive_entries(arc_path)
                year_map = extract_jids_from_entries(entries)
                total_jids = sum(len(s) for s in year_map.values())
                for y, jids in year_map.items():
                    new_jids_by_year[y].update(jids)
                indexed_map[arc_name] = {
                    "size": arc["size"],
                    "jid_count": total_jids,
                    "years": sorted(year_map.keys(), key=lambda x: int(x)),
                    "indexed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                }
                processed_count += 1
                print(
                    f"  -> {total_jids:,} JIDs across {len(year_map)} year(s): "
                    f"{', '.join(sorted(year_map.keys(), key=lambda x: int(x))[:8])}"
                )
            finally:
                if temp_downloaded and arc_path.exists():
                    arc_path.unlink()

    manifest["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest["total_archives"] = len(indexed_map)
    manifest["total_jids_sum"] = sum(int(v.get("jid_count") or 0) for v in indexed_map.values())

    affected_years = sorted(new_jids_by_year.keys(), key=lambda x: int(x))
    print(f"\nMerging & compressing {len(affected_years)} affected ROC year index file(s)...")

    work_out = out_dir if out_dir else pathlib.Path(tempfile.mkdtemp(prefix="lexcite_jid_index_"))
    work_out.mkdir(parents=True, exist_ok=True)
    generated_files: list[pathlib.Path] = []
    year_stats: list[tuple[str, int, int]] = []

    for y in affected_years:
        if args.rebuild:
            merged = set(new_jids_by_year[y])
        else:
            existing_set = load_existing_year_jids(
                y,
                drive_service,
                drive_index_folder_id,
                drive_index_files,
                repo,
                args.release_tag,
                out_dir,
            )
            merged = existing_set | new_jids_by_year[y]
        gz_bytes = encode_gz_jids(merged)
        target = work_out / f"{y}.txt.gz"
        target.write_bytes(gz_bytes)
        generated_files.append(target)
        year_stats.append((y, len(merged), len(gz_bytes)))

    manifest_path = work_out / "manifest.json"
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    generated_files.append(manifest_path)

    total_gz_mb = sum(sz for _, _, sz in year_stats) / (1024 * 1024)
    print(f"Generated {len(year_stats)} year file(s) ({total_gz_mb:.2f} MB compressed) + manifest.json.")

    # Upload step
    uploaded_target = "local"
    if args.storage in {"auto", "gdrive"} and drive_service and folder_id:
        try:
            if not drive_index_folder_id:
                drive_index_folder_id = ensure_drive_subfolder(drive_service, folder_id, INDEX_SUBFOLDER_NAME)
                drive_index_files = list_drive_index_files(drive_service, drive_index_folder_id)
            for p in generated_files:
                mime = "application/json" if p.suffix == ".json" else "application/gzip"
                upsert_drive_bytes(drive_service, drive_index_folder_id, drive_index_files, p.name, p.read_bytes(), mime)
            uploaded_target = f"Google Drive ({INDEX_SUBFOLDER_NAME}/)"
            print(f"Uploaded {len(generated_files)} file(s) to {uploaded_target}.")
        except Exception as exc:
            err_msg = str(exc)
            if args.storage == "gdrive":
                raise
            print(f"[INFO] Google Drive upload unavailable ({err_msg}).")
            if "storageQuotaExceeded" in err_msg:
                print(
                    "[HINT] Service Account cannot create new files in personal My Drive. "
                    "Add GDRIVE_OAUTH_JSON to GitHub Secrets to store directly in Google Drive, "
                    "or using GitHub Release fallback automatically..."
                )
            if gh_release_available(repo):
                gh_release_upload_files(repo, args.release_tag, generated_files)
                uploaded_target = f"GitHub Release ({repo}@{args.release_tag})"
                print(f"Uploaded {len(generated_files)} file(s) to {uploaded_target}.")
            else:
                print(f"[WARN] No GitHub Release fallback configured; files remain in {work_out}")
    elif args.storage == "github-release":
        if not gh_release_available(repo):
            raise RuntimeError("Missing GH_TOKEN or GITHUB_REPOSITORY for --storage github-release.")
        gh_release_upload_files(repo, args.release_tag, generated_files)
        uploaded_target = f"GitHub Release ({repo}@{args.release_tag})"
        print(f"Uploaded {len(generated_files)} file(s) to {uploaded_target}.")

    # Write GitHub Actions Step Summary if running in CI
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        lines = [
            "## JID 年度索引建置摘要",
            "",
            f"- **本次掃描月包數**：`{processed_count}`（累計已建索引：`{len(indexed_map)}` / `{len(all_archives)}`）",
            f"- **更新年度檔數**：`{len(year_stats)}`（共 `{total_gz_mb:.2f} MB` 壓縮檔）",
            f"- **索引儲存位置**：`{uploaded_target}`",
            "",
        ]
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    if not out_dir:
        shutil.rmtree(work_out, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
