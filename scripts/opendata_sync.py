#!/usr/bin/env python3
"""
LexCite OpenData Monthly Archive Sync -> Google Drive
1. Authenticates via https://opendata.judicial.gov.tw/api/MemberTokens
2. Lists datasets under category 051 (裁判書) via /data/api/rest/categories/051/resources
3. Downloads target fileSetId archive to a temp file (never saved to repo)
4. Uploads archive to a Google Drive folder using Service Account credentials
   (skips upload if a file with the same name already exists in the folder).
"""
import json
import os
import pathlib
import re
import sys
import tempfile
import urllib.error
import urllib.request

CATEGORIES_URL = "https://opendata.judicial.gov.tw/data/api/rest/categories/051/resources"
TOKEN_URL = "https://opendata.judicial.gov.tw/api/MemberTokens"
FILE_URL_TMPL = "https://opendata.judicial.gov.tw/api/FilesetLists/{fileset_id}/file"


def load_local_env():
    """Load key=value pairs from scripts/.env.sync if present (for Windows Task Scheduler)."""
    env_file = pathlib.Path(__file__).resolve().parent / ".env.sync"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_bearer_token() -> str:
    account = (os.environ.get("OPENDATA_USER") or os.environ.get("judicialid") or "").strip()
    pwd = (os.environ.get("OPENDATA_PWD") or os.environ.get("judicialpasswd") or "").strip()
    if not account or not pwd:
        raise RuntimeError("Missing OPENDATA_USER / OPENDATA_PWD (or judicialid / judicialpasswd) environment variables.")

    payload = json.dumps({"memberAccount": account, "pwd": pwd}).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "LexCite-Sync/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"OpenData auth HTTP {exc.code}") from None

    token = data.get("token")
    if not token:
        msg = data.get("message", "Authentication failed")
        raise RuntimeError(f"OpenData auth failed: {msg}")
    return token


def list_judgment_filesets(token: str) -> list[dict]:
    req = urllib.request.Request(
        CATEGORIES_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "LexCite-Sync/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        datasets = json.loads(resp.read().decode("utf-8"))

    results = []
    for ds in datasets:
        title = ds.get("title", "")
        for fs in ds.get("filesets", []):
            results.append(
                {
                    "datasetId": ds.get("datasetId"),
                    "title": title,
                    "fileSetId": fs.get("fileSetId"),
                    "format": (fs.get("resourceFormat") or "").upper(),
                    "description": fs.get("resourceDescription", ""),
                }
            )
    return results


def download_fileset(
    token: str,
    fileset_id: int,
    dest_dir: pathlib.Path,
    fallback_name: str,
    skip_if_exists: bool = False,
    retries: int = 3,
) -> tuple[pathlib.Path, bool]:
    import time
    import urllib.parse

    url = FILE_URL_TMPL.format(fileset_id=fileset_id)
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "User-Agent": "LexCite-Sync/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=300) as resp:
                cd = resp.headers.get("Content-Disposition", "")
                m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', cd, re.I)
                filename = urllib.parse.unquote(m.group(1)) if m else fallback_name
                filename = pathlib.Path(filename).name
                dest_path = dest_dir / filename
                if skip_if_exists and dest_path.exists() and dest_path.stat().st_size > 0:
                    return dest_path, True

                part_path = dest_dir / f"{filename}.part"
                with open(part_path, "wb") as f:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                part_path.replace(dest_path)
            return dest_path, False
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                wait_s = attempt * 3
                print(f"  Attempt {attempt}/{retries} failed ({exc}); retrying in {wait_s}s...")
                time.sleep(wait_s)
    raise RuntimeError(f"Failed after {retries} attempts: {last_err}")


def get_gdrive_credentials():
    oauth_file = os.environ.get("GDRIVE_OAUTH_FILE", "").strip()
    oauth_raw = os.environ.get("GDRIVE_OAUTH_JSON", "").strip()
    if oauth_file and pathlib.Path(oauth_file).exists():
        oauth_info = json.loads(pathlib.Path(oauth_file).read_text(encoding="utf-8"))
    elif oauth_raw:
        oauth_info = json.loads(oauth_raw)
    else:
        oauth_info = None

    if oauth_info:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        creds = Credentials(
            token=None,
            refresh_token=oauth_info["refresh_token"],
            token_uri=oauth_info.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=oauth_info["client_id"],
            client_secret=oauth_info["client_secret"],
            scopes=["https://www.googleapis.com/auth/drive"],
        )
        creds.refresh(Request())
        return creds

    sa_file = os.environ.get("GDRIVE_SERVICE_ACCOUNT_FILE", "").strip()
    sa_raw = os.environ.get("GDRIVE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_file and pathlib.Path(sa_file).exists():
        sa_info = json.loads(pathlib.Path(sa_file).read_text(encoding="utf-8"))
    elif sa_raw:
        sa_info = json.loads(sa_raw)
    else:
        raise RuntimeError(
            "Missing Google Drive credentials (GDRIVE_OAUTH_JSON or GDRIVE_SERVICE_ACCOUNT_JSON)."
        )

    from google.oauth2 import service_account

    return service_account.Credentials.from_service_account_info(
        sa_info, scopes=["https://www.googleapis.com/auth/drive"]
    )


def upload_to_gdrive(local_path: pathlib.Path, folder_id: str) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = get_gdrive_credentials()
    service = build("drive", "v3", credentials=creds, cache_discovery=False)

    # Check for existing file with same name in target folder
    safe_name = local_path.name.replace("'", "\\'")
    q = f"name = '{safe_name}' and '{folder_id}' in parents and trashed = false"
    existing = service.files().list(q=q, fields="files(id, name)", supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
    if existing.get("files"):
        existing_id = existing["files"][0]["id"]
        print(f"Already exists in Google Drive: {local_path.name} (id={existing_id})")
        return existing_id

    file_metadata = {"name": local_path.name, "parents": [folder_id]}
    media = MediaFileUpload(str(local_path), resumable=True, chunksize=8 * 1024 * 1024)
    created = (
        service.files()
        .create(body=file_metadata, media_body=media, fields="id", supportsAllDrives=True)
        .execute()
    )
    file_id = created["id"]
    print(f"Uploaded to Google Drive: {local_path.name} (id={file_id})")
    return file_id


def run_oauth_setup():
    """Interactive helper to mint a Google Drive OAuth refresh token for personal Google One quota."""
    import getpass
    import shutil
    import subprocess
    import urllib.parse

    client_id = input("Enter OAuth Client ID: ").strip()
    client_secret = getpass.getpass("Enter OAuth Client Secret (hidden): ").strip()
    redirect_uri = "http://localhost:8080/"
    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/drive",
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    print("\n1. Open this URL in your browser and authorize with your Google account:")
    print(f"https://accounts.google.com/o/oauth2/v2/auth?{params}\n")
    print("2. After clicking Allow, your browser will redirect to http://localhost:8080/?code=...")
    print("   (Even if the page says 'site cannot be reached', copy the ENTIRE URL from the address bar.)")
    redirected = input("\nPaste the redirected URL (or code) here: ").strip()

    if redirected.startswith("http"):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(redirected).query)
        code = qs.get("code", [""])[0]
    else:
        code = redirected
    if not code:
        raise RuntimeError("Could not extract authorization code.")

    body = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        tokens = json.loads(resp.read().decode("utf-8"))

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise RuntimeError(f"No refresh_token returned: {tokens}")

    oauth_json = json.dumps(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "token_uri": "https://oauth2.googleapis.com/token",
        },
        indent=2,
    )

    if shutil.which("gcloud"):
        ans = input("\nUpload directly to GCP Secret Manager (GDRIVE_OAUTH_JSON) without saving to disk? [Y/n]: ").strip().lower()
        if ans in ("", "y", "yes"):
            res = subprocess.run(
                ["gcloud", "secrets", "create", "GDRIVE_OAUTH_JSON", "--data-file=-"],
                input=oauth_json.encode("utf-8"),
                check=False,
            )
            if res.returncode != 0:
                subprocess.run(
                    ["gcloud", "secrets", "versions", "add", "GDRIVE_OAUTH_JSON", "--data-file=-"],
                    input=oauth_json.encode("utf-8"),
                    check=True,
                )
            print("Uploaded GDRIVE_OAUTH_JSON directly to GCP Secret Manager (no temp file written).")
            return

    with tempfile.TemporaryDirectory() as secure_dir:
        os.chmod(secure_dir, 0o700)
        out_path = pathlib.Path(secure_dir) / "gdrive_oauth.json"
        fd = os.open(str(out_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(oauth_json)
        print(f"\nSaved OAuth credentials to restricted (0600) temp file: {out_path}")
        print("Upload it in another terminal (e.g. `gcloud secrets create GDRIVE_OAUTH_JSON --data-file=...`),")
        input("then press Enter here to automatically delete the temp file...")


def probe_fileset_info(token: str, fileset: dict) -> dict:
    """Fetch filename and byte size via HEAD (with Range GET fallback) without downloading the body."""
    import urllib.parse

    fs_id = fileset["fileSetId"]
    url = FILE_URL_TMPL.format(fileset_id=fs_id)
    headers = {
        "Authorization": f"Bearer {token}",
        "User-Agent": "LexCite-Sync/1.0",
    }

    def _extract(resp):
        cd = resp.headers.get("Content-Disposition", "")
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', cd, re.I)
        filename = urllib.parse.unquote(m.group(1)) if m else ""
        filename = pathlib.Path(filename).name if filename else ""

        size_bytes = 0
        cr = resp.headers.get("Content-Range", "")
        m_cr = re.search(r"/(\d+)$", cr.strip())
        if m_cr:
            size_bytes = int(m_cr.group(1))
        elif resp.headers.get("Content-Length"):
            try:
                size_bytes = int(resp.headers["Content-Length"])
            except ValueError:
                size_bytes = 0
        return filename, size_bytes

    try:
        req = urllib.request.Request(url, headers=headers, method="HEAD")
        with urllib.request.urlopen(req, timeout=20) as resp:
            filename, size_bytes = _extract(resp)
            if size_bytes > 0 or filename:
                return {**fileset, "filename": filename, "size_bytes": size_bytes}
    except Exception:
        pass

    try:
        req = urllib.request.Request(url, headers={**headers, "Range": "bytes=0-0"}, method="GET")
        with urllib.request.urlopen(req, timeout=20) as resp:
            filename, size_bytes = _extract(resp)
            return {**fileset, "filename": filename, "size_bytes": size_bytes}
    except Exception as exc:
        return {**fileset, "filename": "", "size_bytes": 0, "error": str(exc)}


def list_drive_existing_names(folder_id: str) -> dict[str, str]:
    """Return {filename: file_id} for all non-trashed files currently in target Google Drive folder."""
    from googleapiclient.discovery import build

    creds = get_gdrive_credentials()
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    existing = {}
    page_token = None
    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(id, name)",
                pageSize=1000,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        for f in resp.get("files", []):
            existing[f["name"]] = f["id"]
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return existing


def print_inventory(token: str, filesets: list[dict], folder_id: str):
    from concurrent.futures import ThreadPoolExecutor

    archives = [
        f
        for f in filesets
        if f["format"] in {"RAR", "7Z", "ZIP"} and "Delete" not in f["title"]
    ]
    print(f"Total filesets in category 051: {len(filesets)} (archives excluding Delete-Infor: {len(archives)})")
    print("Probing file sizes...")

    with ThreadPoolExecutor(max_workers=8) as pool:
        probed = list(pool.map(lambda fs: probe_fileset_info(token, fs), archives))

    existing = {}
    if folder_id:
        try:
            existing = list_drive_existing_names(folder_id)
        except Exception as exc:
            print(f"Warning: could not check Google Drive folder: {exc}")

    total_bytes = 0
    for idx, item in enumerate(probed, 1):
        sb = item.get("size_bytes", 0)
        total_bytes += sb
        mb = sb / (1024 * 1024)
        fname = item.get("filename") or "-"
        in_drive = " [IN DRIVE]" if fname in existing else ""
        err = f" [ERR: {item['error']}]" if item.get("error") else ""
        print(f"{idx:3d}. id={item['fileSetId']} | {item['format']} | {mb:7.1f} MB | {fname} | {item['title']}{in_drive}{err}")

    total_gb = total_bytes / (1024 * 1024 * 1024)
    print(f"\nSUMMARY: {len(probed)} archives | Total known size: {total_gb:.2f} GB ({total_bytes / (1024 * 1024):.1f} MB)")


def main():
    import urllib.parse  # noqa: F401

    load_local_env()
    args = sys.argv[1:]
    if args and args[0].strip() == "--auth":
        run_oauth_setup()
        return

    mode = os.environ.get("SYNC_MODE", "").strip().lower()
    download_dir_raw = os.environ.get("DOWNLOAD_DIR", "").strip()
    target_fs_id = ""

    i = 0
    while i < len(args):
        a = args[i].strip()
        if a == "--list":
            mode = "list"
        elif a == "--download-dir" and i + 1 < len(args):
            download_dir_raw = args[i + 1].strip()
            i += 1
        elif a.startswith("--download-dir="):
            download_dir_raw = a.split("=", 1)[1].strip()
        elif a and not a.startswith("-"):
            target_fs_id = a
        i += 1

    download_dir = pathlib.Path(download_dir_raw).expanduser() if download_dir_raw else None
    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
    if not download_dir and not folder_id and mode != "list":
        raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable (or pass --download-dir).")

    token = get_bearer_token()
    filesets = list_judgment_filesets(token)
    print(f"Found {len(filesets)} filesets in category 051.")

    if mode == "list":
        print_inventory(token, filesets, folder_id)
        return

    if target_fs_id:
        matches = [f for f in filesets if str(f["fileSetId"]) == target_fs_id]
        if not matches:
            raise RuntimeError(f"fileSetId {target_fs_id} not found in category 051.")
        targets = matches
    else:
        rar_candidates = [
            f
            for f in filesets
            if f["format"] in {"RAR", "7Z", "ZIP"} and "Delete" not in f["title"]
        ]
        if not rar_candidates:
            raise RuntimeError("No monthly judgment archive found in category 051.")
        default_limit = "all" if download_dir else "1"
        limit_raw = os.environ.get("SYNC_LIMIT", default_limit).strip().lower()
        if limit_raw == "all":
            targets = rar_candidates
        else:
            limit = max(1, int(limit_raw))
            targets = rar_candidates[:limit]

    if download_dir:
        download_dir.mkdir(parents=True, exist_ok=True)
        print(f"Local batch download mode -> {download_dir.resolve()} ({len(targets)} files)")
        ok_count, skip_count, fail_list = 0, 0, []
        for idx, chosen in enumerate(targets, 1):
            fs_id = chosen["fileSetId"]
            ext = chosen["format"].lower() or "rar"
            safe_title = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", chosen["title"]).strip("_")
            fallback_name = f"{safe_title}_{fs_id}.{ext}"

            probed = probe_fileset_info(token, chosen)
            expected_name = probed.get("filename")
            if expected_name and (download_dir / expected_name).exists() and (download_dir / expected_name).stat().st_size > 0:
                print(f"[{idx}/{len(targets)}] Skip (already downloaded): {expected_name}")
                skip_count += 1
                continue

            print(f"[{idx}/{len(targets)}] Downloading: id={fs_id} | {chosen['title']} ({chosen['format']})")
            try:
                downloaded, skipped = download_fileset(
                    token, fs_id, download_dir, fallback_name, skip_if_exists=True, retries=3
                )
                if skipped:
                    print(f"  Skip (already downloaded): {downloaded.name}")
                    skip_count += 1
                else:
                    size_mb = downloaded.stat().st_size / (1024 * 1024)
                    print(f"  Saved: {downloaded.name} ({size_mb:.1f} MB)")
                    ok_count += 1
            except Exception as exc:
                print(f"  [WARN] Failed id={fs_id} ({chosen['title']}): {exc}")
                fail_list.append((fs_id, chosen["title"], str(exc)))

        print(f"\nDONE: downloaded={ok_count}, skipped={skip_count}, failed={len(fail_list)}")
        if fail_list:
            print("Failed items (re-run the same command to retry only failed/missing files):")
            for fs_id, title, err in fail_list:
                print(f"  - id={fs_id} | {title}: {err}")
        return

    existing_drive = list_drive_existing_names(folder_id)

    for idx, chosen in enumerate(targets, 1):
        fs_id = chosen["fileSetId"]
        ext = chosen["format"].lower() or "rar"
        safe_title = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", chosen["title"]).strip("_")
        fallback_name = f"{safe_title}_{fs_id}.{ext}"

        probed = probe_fileset_info(token, chosen)
        expected_name = probed.get("filename") or fallback_name
        if expected_name in existing_drive:
            print(f"[{idx}/{len(targets)}] Already exists in Google Drive: {expected_name} (id={existing_drive[expected_name]})")
            continue

        print(f"[{idx}/{len(targets)}] Selected: fileSetId={fs_id} | {chosen['title']} ({chosen['format']})")
        with tempfile.TemporaryDirectory() as tmpdir:
            downloaded, _ = download_fileset(token, fs_id, pathlib.Path(tmpdir), fallback_name)
            size_mb = downloaded.stat().st_size / (1024 * 1024)
            print(f"Downloaded {downloaded.name} ({size_mb:.1f} MB) to temp dir.")
            file_id = upload_to_gdrive(downloaded, folder_id)
            existing_drive[downloaded.name] = file_id


if __name__ == "__main__":
    main()
