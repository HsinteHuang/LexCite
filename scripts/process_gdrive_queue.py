#!/usr/bin/env python3
"""
LexCite Phase-1 Queue Processor (for GitHub Actions or local CLI).
1. Reads `pending` items from GAS_QUEUE_URL (or processes MANUAL_JID if provided).
2. Looks up matching YYYYMM*.rar in Google Drive (`GDRIVE_FOLDER_ID`).
3. Downloads the monthly .rar to a temporary directory and extracts ONLY the matching JID JSON via `lsar`/`unar`.
4. Generates initial CitationGraph + case JSON via `fetch_and_parse.process_judgment_dict()`.
5. Falls back to Judicial Yuan /JDoc API if the monthly .rar is not in Google Drive yet and API credentials exist.
6. Calls GAS `mark_graphed` (using GAS_ADMIN_KEY) so the homepage shows "初版已建圖（待補截圖）".
"""
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import urllib.request

from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from fetch_and_parse import process_jid, process_judgment_dict
from opendata_sync import get_gdrive_credentials, load_local_env


def fetch_pending_from_gas(gas_url: str) -> list[dict]:
    req = urllib.request.Request(gas_url, headers={"User-Agent": "LexCite-Queue/1.0"}, method="GET")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(f"GAS GET error: {data}")
    items = data.get("pendingItems") or []
    return [item for item in items if item.get("status") in {"pending", "waiting_archive"}]


def update_gas_status(
    gas_url: str,
    admin_key: str,
    fjud_id: str,
    action: str,
    error_msg: str = "",
    note: str = "",
):
    if not gas_url or not admin_key:
        return
    payload = {"action": action, "adminKey": admin_key, "fjudId": fjud_id}
    if error_msg:
        payload["error"] = error_msg[:400]
    if note:
        payload["note"] = note[:200]
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        gas_url,
        data=body,
        headers={"Content-Type": "text/plain;charset=utf-8", "User-Agent": "LexCite-Queue/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    if not res.get("ok"):
        print(f"Warning: GAS {action} failed for {fjud_id}: {res.get('error')}")


def find_month_rar(drive_service, folder_id: str, yyyymm: str) -> dict | None:
    q = f"name contains '{yyyymm}' and '{folder_id}' in parents and trashed = false"
    resp = (
        drive_service.files()
        .list(
            q=q,
            fields="files(id, name, size)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        .execute()
    )
    files = [
        f
        for f in resp.get("files", [])
        if f["name"].startswith(yyyymm) and f["name"].lower().endswith((".rar", ".7z", ".zip"))
    ]
    if not files:
        return None
    files.sort(key=lambda x: x["name"], reverse=True)
    return files[0]


def download_drive_file(drive_service, file_id: str, dest_path: pathlib.Path):
    request = drive_service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(dest_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=16 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()


def extract_jid_json_from_archive(archive_path: pathlib.Path, fjud_id: str) -> dict | None:
    lsar_out = subprocess.check_output(["lsar", str(archive_path)], text=True, encoding="utf-8", errors="replace")
    target_entry = None
    jid_lower = fjud_id.lower()
    for line in lsar_out.splitlines():
        entry = line.strip()
        if not entry or not entry.lower().endswith(".json"):
            continue
        if jid_lower in entry.lower():
            target_entry = entry
            break

    if not target_entry:
        return None

    with tempfile.TemporaryDirectory() as extract_dir:
        subprocess.run(
            ["unar", "-f", "-o", extract_dir, str(archive_path), target_entry],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        extracted_files = list(pathlib.Path(extract_dir).rglob("*.json"))
        if not extracted_files:
            return None
        return json.loads(extracted_files[0].read_text(encoding="utf-8"))


def main():
    load_local_env()
    gas_url = (os.environ.get("GAS_QUEUE_URL") or os.environ.get("NEXT_PUBLIC_GAS_QUEUE_URL") or "").strip()
    admin_key = os.environ.get("GAS_ADMIN_KEY", "").strip()
    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
    if not folder_id:
        raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable.")
    manual_jid = (sys.argv[1].strip() if len(sys.argv) > 1 else os.environ.get("MANUAL_JID", "")).strip()

    if manual_jid:
        items = [{"fjudId": manual_jid, "status": "pending"}]
    elif gas_url:
        items = fetch_pending_from_gas(gas_url)
    else:
        print("No MANUAL_JID or GAS_QUEUE_URL configured. Exiting.")
        return

    if not items:
        print("No pending items in Google Drive queue.")
        return

    print(f"Found {len(items)} pending/waiting item(s) to check.")
    creds = get_gdrive_credentials()
    drive_service = build("drive", "v3", credentials=creds, cache_discovery=False)

    index_store = None
    try:
        from resolve_citation_urls import YearIndexStore, resolve_case_file

        index_store = YearIndexStore(
            folder_id=folder_id,
            repo=os.environ.get("GITHUB_REPOSITORY", ""),
            drive_service=drive_service,
        )
    except Exception as exc:
        print(f"[INFO] Citation URL auto-resolver disabled: {exc}")

    def _try_resolve(case_path: pathlib.Path) -> None:
        if not index_store:
            return
        try:
            res, tot = resolve_case_file(case_path, index_store)
            print(f"Resolved citation URLs for {case_path.name}: {res}/{tot}")
        except Exception as exc:
            print(f"[WARN] Citation URL resolution failed for {case_path.name}: {exc}")

    with tempfile.TemporaryDirectory() as cache_dir_raw:
        cache_dir = pathlib.Path(cache_dir_raw)
        for item in items:
            jid = item["fjudId"].strip()
            current_status = item.get("status", "pending")
            parts = jid.split(",")
            jdate = parts[4].strip() if len(parts) >= 5 else ""
            yyyymm = jdate[:6] if re.match(r"^\d{6,8}$", jdate) else ""

            print(f"\n=== Processing {jid} (month={yyyymm or '?'}, status={current_status}) ===")
            try:
                doc_json = None
                if yyyymm:
                    rar_meta = find_month_rar(drive_service, folder_id, yyyymm)
                    if rar_meta:
                        local_archive = cache_dir / rar_meta["name"]
                        if not local_archive.exists():
                            print(f"Downloading {rar_meta['name']} from Google Drive...")
                            download_drive_file(drive_service, rar_meta["id"], local_archive)
                        doc_json = extract_jid_json_from_archive(local_archive, jid)
                        if doc_json:
                            print(f"Extracted {jid} from {rar_meta['name']}.")
                        else:
                            print(f"{jid} not found inside {rar_meta['name']}.")
                    else:
                        print(f"No {yyyymm} archive found in Google Drive yet.")

                if doc_json is not None:
                    out_path = process_judgment_dict(doc_json, fallback_jid=jid)
                    _try_resolve(out_path)
                    update_gas_status(gas_url, admin_key, jid, "mark_graphed")
                elif (
                    (os.environ.get("JUDICIAL_API_USER") or os.environ.get("OPENDATA_USER"))
                    and (os.environ.get("JUDICIAL_API_PASSWORD") or os.environ.get("OPENDATA_PWD"))
                ):
                    import datetime

                    cst_hour = datetime.datetime.now(
                        datetime.timezone(datetime.timedelta(hours=8))
                    ).hour
                    if 0 <= cst_hour < 6:
                        print(f"Falling back to Judicial Yuan /JDoc API for {jid} (CST {cst_hour:02d}:xx)...")
                        out_path = process_jid(jid)
                        _try_resolve(out_path)
                        update_gas_status(gas_url, admin_key, jid, "mark_graphed")
                    else:
                        note = f"待 {yyyymm} 月份資料庫收錄（或凌晨開放時段擷取）" if yyyymm else "待凌晨開放時段擷取"
                        print(f"Outside 00:00-06:00 CST window; marking waiting_archive for {jid}.")
                        if current_status != "waiting_archive" or item.get("note") != note:
                            update_gas_status(gas_url, admin_key, jid, "mark_waiting_archive", note=note)
                else:
                    note = f"待 {yyyymm} 月份資料庫收錄" if yyyymm else "待資料庫收錄"
                    print(f"Marking waiting_archive for {jid}: {note}")
                    if current_status != "waiting_archive" or item.get("note") != note:
                        update_gas_status(gas_url, admin_key, jid, "mark_waiting_archive", note=note)
            except Exception as exc:
                print(f"Error processing {jid}: {exc}")
                update_gas_status(gas_url, admin_key, jid, "mark_failed", str(exc))


if __name__ == "__main__":
    main()
