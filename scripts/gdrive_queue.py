#!/usr/bin/env python3
"""
LexCite Google Drive Pending Queue Manager
Reads / updates `pending_queue.json` inside the Google Drive LexCite folder.

Usage:
  python3 scripts/gdrive_queue.py list
  python3 scripts/gdrive_queue.py mark-done <JID>
  python3 scripts/gdrive_queue.py mark-failed <JID> "<reason>"
"""
import datetime
import io
import json
import os
import sys

from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from opendata_sync import get_gdrive_credentials, load_local_env

QUEUE_FILENAME = "pending_queue.json"


def get_service():
    creds = get_gdrive_credentials()
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def find_queue_file(service, folder_id: str) -> str | None:
    q = f"name = '{QUEUE_FILENAME}' and '{folder_id}' in parents and trashed = false"
    resp = (
        service.files()
        .list(q=q, fields="files(id, name)", supportsAllDrives=True, includeItemsFromAllDrives=True)
        .execute()
    )
    files = resp.get("files", [])
    return files[0]["id"] if files else None


def read_queue(service, folder_id: str) -> tuple[str | None, list[dict]]:
    file_id = find_queue_file(service, folder_id)
    if not file_id:
        return None, []
    content = service.files().get_media(fileId=file_id).execute()
    text = content.decode("utf-8").strip()
    if not text:
        return file_id, []
    data = json.loads(text)
    return file_id, data if isinstance(data, list) else []


def write_queue(service, folder_id: str, file_id: str | None, queue: list[dict]) -> str:
    raw = json.dumps(queue, ensure_ascii=False, indent=2).encode("utf-8")
    media = MediaIoBaseUpload(io.BytesIO(raw), mimetype="text/plain", resumable=False)
    if file_id:
        updated = (
            service.files()
            .update(fileId=file_id, media_body=media, fields="id", supportsAllDrives=True)
            .execute()
        )
        return updated["id"]
    created = (
        service.files()
        .create(
            body={"name": QUEUE_FILENAME, "parents": [folder_id]},
            media_body=media,
            fields="id",
            supportsAllDrives=True,
        )
        .execute()
    )
    return created["id"]


def main():
    load_local_env()
    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
    if not folder_id:
        raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable.")
    cmd = sys.argv[1].strip() if len(sys.argv) > 1 else "list"

    service = get_service()
    file_id, queue = read_queue(service, folder_id)

    if cmd == "list":
        pending = [item for item in queue if item.get("status") == "pending"]
        print(f"Queue items: {len(queue)} total, {len(pending)} pending")
        for idx, item in enumerate(queue, 1):
            print(
                f"{idx:3d}. [{item.get('status', '?')}] {item.get('fjudId')} | {item.get('createdAt', '')}"
            )
        return

    if cmd in {"mark-done", "mark-failed"}:
        if len(sys.argv) < 3:
            raise RuntimeError(f"Usage: {sys.argv[0]} {cmd} <JID>")
        target_jid = sys.argv[2].strip()
        new_status = "done" if cmd == "mark-done" else "failed"
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        matched = False
        for item in queue:
            if str(item.get("fjudId", "")).lower() == target_jid.lower():
                item["status"] = new_status
                item["updatedAt"] = now
                if cmd == "mark-failed" and len(sys.argv) > 3:
                    item["error"] = sys.argv[3]
                matched = True
        if not matched:
            raise RuntimeError(f"JID {target_jid} not found in {QUEUE_FILENAME}")
        write_queue(service, folder_id, file_id, queue)
        print(f"Updated {target_jid} -> {new_status}")
        return

    raise RuntimeError(f"Unknown command: {cmd}")


if __name__ == "__main__":
    main()
