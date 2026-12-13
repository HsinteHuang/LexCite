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
                expected_len = 0
                if resp.headers.get("Content-Length"):
                    try:
                        expected_len = int(resp.headers["Content-Length"])
                    except ValueError:
                        expected_len = 0

                dest_path = dest_dir / filename
                if skip_if_exists and dest_path.exists():
                    local_size = dest_path.stat().st_size
                    if local_size > 0 and (expected_len == 0 or local_size == expected_len):
                        return dest_path, True

                part_path = dest_dir / f"{filename}.part"
                written = 0
                with open(part_path, "wb") as f:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        f.write(chunk)
                        written += len(chunk)
                if expected_len > 0 and written != expected_len:
                    raise IOError(f"Incomplete download: got {written} bytes, expected {expected_len} bytes")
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
        required_oauth = ("refresh_token", "client_id", "client_secret")
        missing_keys = [k for k in required_oauth if not oauth_info.get(k)]
        if missing_keys:
            print(
                f"[WARN] GDRIVE_OAUTH_JSON is missing required field(s): {', '.join(missing_keys)} "
                "(looks like an OAuth client secret file instead of an authorized token JSON from `--auth`). "
                "Falling back to GDRIVE_SERVICE_ACCOUNT_JSON if configured."
            )
        else:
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


def upload_to_gdrive(
    local_path: pathlib.Path,
    folder_id: str,
    service=None,
    skip_existing_check: bool = False,
    show_progress: bool = False,
    retries: int = 3,
) -> str:
    import time
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    if service is None:
        creds = get_gdrive_credentials()
        service = build("drive", "v3", credentials=creds, cache_discovery=False)

    if not skip_existing_check:
        safe_name = local_path.name.replace("'", "\\'")
        q = f"name = '{safe_name}' and '{folder_id}' in parents and trashed = false"
        existing = (
            service.files()
            .list(q=q, fields="files(id, name)", supportsAllDrives=True, includeItemsFromAllDrives=True)
            .execute()
        )
        if existing.get("files"):
            existing_id = existing["files"][0]["id"]
            print(f"Already exists in Google Drive: {local_path.name} (id={existing_id})")
            return existing_id

    file_metadata = {"name": local_path.name, "parents": [folder_id]}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            media = MediaFileUpload(str(local_path), resumable=True, chunksize=8 * 1024 * 1024)
            request = service.files().create(
                body=file_metadata, media_body=media, fields="id", supportsAllDrives=True
            )
            response = None
            last_pct = -1
            while response is None:
                status, response = request.next_chunk(num_retries=3)
                if show_progress and status:
                    pct = int(status.progress() * 100)
                    if pct >= last_pct + 20 or pct == 100:
                        print(f"    Upload progress: {pct}%", flush=True)
                        last_pct = pct
            file_id = response["id"]
            print(f"Uploaded to Google Drive: {local_path.name} (id={file_id})")
            return file_id
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                wait_s = attempt * 5
                print(f"  Upload attempt {attempt}/{retries} failed ({exc}); retrying in {wait_s}s...")
                time.sleep(wait_s)
    raise RuntimeError(f"Upload failed after {retries} attempts: {last_err}")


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


def probe_fileset_info(token: str, fileset: dict, retries: int = 3) -> dict:
    """Fetch filename and byte size via HEAD (with Range GET fallback) with automatic retries."""
    import time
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

    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers, method="HEAD")
            with urllib.request.urlopen(req, timeout=25) as resp:
                filename, size_bytes = _extract(resp)
                if size_bytes > 0 or filename:
                    return {**fileset, "filename": filename, "size_bytes": size_bytes}
        except Exception as exc:
            last_err = exc

        try:
            req = urllib.request.Request(url, headers={**headers, "Range": "bytes=0-0"}, method="GET")
            with urllib.request.urlopen(req, timeout=25) as resp:
                filename, size_bytes = _extract(resp)
                if size_bytes > 0 or filename:
                    return {**fileset, "filename": filename, "size_bytes": size_bytes}
        except Exception as exc:
            last_err = exc

        if attempt < retries:
            time.sleep(attempt * 2)

    return {**fileset, "filename": "", "size_bytes": 0, "error": str(last_err or "probe failed")}


def list_drive_existing_files(folder_id: str, service=None) -> dict[str, dict]:
    """Return {filename: {'id': file_id, 'size': size_bytes}} for all non-trashed files in target folder."""
    from googleapiclient.discovery import build

    if service is None:
        creds = get_gdrive_credentials()
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
    existing = {}
    page_token = None
    while True:
        resp = (
            service.files()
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
            existing[f["name"]] = {"id": f["id"], "size": int(f.get("size") or 0)}
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return existing


def list_drive_existing_names(folder_id: str) -> dict[str, str]:
    """Return {filename: file_id} for all non-trashed files currently in target Google Drive folder."""
    return {name: info["id"] for name, info in list_drive_existing_files(folder_id).items()}


ARCHIVE_EXTS = (".rar", ".7z", ".zip")


def check_archive_header(path: pathlib.Path) -> tuple[bool, str]:
    """Verify the first bytes match a valid RAR / 7z / ZIP archive signature."""
    try:
        size = path.stat().st_size
        if size < 16:
            return False, f"file too small ({size} bytes)"
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError as exc:
        return False, f"read error: {exc}"

    ext = path.suffix.lower()
    if ext == ".rar":
        if head.startswith(b"Rar!\x1a\x07\x00") or head.startswith(b"Rar!\x1a\x07\x01\x00") or head.startswith(b"RE~^"):
            return True, "ok"
        return False, f"invalid RAR header: {head[:8]!r}"
    if ext == ".7z":
        if head.startswith(b"7z\xbc\xaf\x27\x1c"):
            return True, "ok"
        return False, f"invalid 7z header: {head[:8]!r}"
    if ext == ".zip":
        if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
            return True, "ok"
        return False, f"invalid ZIP header: {head[:8]!r}"
    return True, "ok"


def verify_local_dir(token: str, filesets: list[dict], local_dir: pathlib.Path) -> int:
    """Verify local downloaded archives against Judicial Yuan OpenData (filename, exact byte size, archive header)."""
    from concurrent.futures import ThreadPoolExecutor

    if not local_dir.exists() or not local_dir.is_dir():
        raise RuntimeError(f"Directory does not exist: {local_dir}")

    archives = [
        f
        for f in filesets
        if f["format"] in {"RAR", "7Z", "ZIP"} and "Delete" not in f["title"]
    ]
    print(f"OpenData category 051 archives (excluding Delete-Infor): {len(archives)}")
    print("Probing remote filenames and exact byte sizes (2 threads, 3 retries, no download)...")

    probed = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for idx, res in enumerate(pool.map(lambda fs: probe_fileset_info(token, fs, retries=3), archives), 1):
            probed.append(res)
            if idx % 50 == 0 or idx == len(archives):
                print(f"  Probed {idx}/{len(archives)}...", flush=True)

    local_archives = {
        p.name: p
        for p in local_dir.iterdir()
        if p.is_file() and p.name.lower().endswith(ARCHIVE_EXTS)
    }
    part_files = sorted(
        p.name for p in local_dir.iterdir() if p.is_file() and p.name.lower().endswith(".part")
    )

    ok_items = []
    missing_items = []
    size_mismatch_items = []
    bad_header_items = []
    probe_error_items = []
    expected_names = set()
    remote_total_bytes = 0

    for item in probed:
        fname = item.get("filename") or ""
        remote_size = int(item.get("size_bytes") or 0)
        remote_total_bytes += remote_size
        if item.get("error") or not fname:
            probe_error_items.append(item)
            continue
        expected_names.add(fname)
        local_path = local_archives.get(fname)
        if not local_path:
            missing_items.append(item)
            continue
        local_size = local_path.stat().st_size
        if remote_size > 0 and local_size != remote_size:
            size_mismatch_items.append((item, local_size, remote_size))
            continue
        hdr_ok, hdr_msg = check_archive_header(local_path)
        if not hdr_ok:
            bad_header_items.append((item, hdr_msg))
            continue
        ok_items.append(item)

    extra_names = sorted(name for name in local_archives if name not in expected_names)
    local_total_bytes = sum(p.stat().st_size for p in local_archives.values())

    remote_gb = remote_total_bytes / (1024 ** 3)
    local_gb = local_total_bytes / (1024 ** 3)

    print("\n================ VERIFY SUMMARY ================")
    print(f"Local directory     : {local_dir.resolve()}")
    print(f"OpenData archives   : {len(probed)} files ({remote_gb:.2f} GB)")
    print(f"Local archives      : {len(local_archives)} files ({local_gb:.2f} GB)")
    print(f"  [OK] Exact match  : {len(ok_items)}")
    print(f"  [!] Missing       : {len(missing_items)}")
    print(f"  [!] Size mismatch : {len(size_mismatch_items)}")
    print(f"  [!] Bad header    : {len(bad_header_items)}")
    print(f"  [!] Probe errors  : {len(probe_error_items)}")
    print(f"  [i] Extra / stale : {len(extra_names)}")
    print(f"  [i] .part files   : {len(part_files)}")

    if missing_items:
        print("\n--- Missing (in OpenData, not in local dir) ---")
        for item in missing_items:
            mb = (item.get("size_bytes") or 0) / (1024 * 1024)
            print(f"  - id={item['fileSetId']} | {mb:7.1f} MB | {item['filename']} | {item['title']}")

    if size_mismatch_items:
        print("\n--- Size Mismatch (incomplete / corrupted download) ---")
        for item, lsz, rsz in size_mismatch_items:
            print(f"  - id={item['fileSetId']} | {item['filename']} | local={lsz:,} B vs remote={rsz:,} B")

    if bad_header_items:
        print("\n--- Bad Archive Header ---")
        for item, msg in bad_header_items:
            print(f"  - id={item['fileSetId']} | {item['filename']} | {msg}")

    if probe_error_items:
        print("\n--- Remote Probe Errors (retry verification later) ---")
        for item in probe_error_items:
            print(f"  - id={item['fileSetId']} | {item['title']} | {item.get('error', 'unknown')}")

    if extra_names:
        print("\n--- Extra / Stale Local Archives (not in current OpenData list) ---")
        for name in extra_names[:50]:
            mb = local_archives[name].stat().st_size / (1024 * 1024)
            print(f"  - {name} ({mb:.1f} MB)")
        if len(extra_names) > 50:
            print(f"  ... and {len(extra_names) - 50} more")

    if part_files:
        print("\n--- Leftover .part Temp Files ---")
        for name in part_files:
            print(f"  - {name}")

    # BigQuery quick cost estimate from verified remote total GB
    est_phys_gib = remote_gb * 1.5
    billable_phys = max(0.0, est_phys_gib - 10.0)
    print("\n--- BigQuery Physical Storage Estimate (Full Verified Set) ---")
    print(
        f"  Remote total: {remote_gb:.2f} GB -> est. Physical ~{est_phys_gib:.1f} GiB "
        f"(billable {billable_phys:.1f} GiB after 10 GiB free)"
    )
    print(
        f"  First 90 days: ~${billable_phys * 0.04:.2f}/mo (~NT${billable_phys * 0.04 * 32.5:.0f}) | "
        f"After 90 days: ~${billable_phys * 0.02:.2f}/mo (~NT${billable_phys * 0.02 * 32.5:.0f})"
    )

    has_issues = bool(missing_items or size_mismatch_items or bad_header_items or probe_error_items)
    if not has_issues:
        print("\nRESULT: ALL MATCHED! Local archives are 100% consistent with OpenData.")
        return 0
    print("\nRESULT: DISCREPANCIES FOUND. Run --download-dir again to repair missing/incomplete files.")
    return 1


def upload_local_dir(local_dir: pathlib.Path, folder_id: str) -> int:
    """Upload all valid local archives missing from Google Drive via 8 MB resumable chunked API."""
    from googleapiclient.discovery import build

    if not local_dir.exists() or not local_dir.is_dir():
        raise RuntimeError(f"Directory does not exist: {local_dir}")

    creds = get_gdrive_credentials()
    service = build("drive", "v3", credentials=creds, cache_discovery=False)

    print("Listing existing files in Google Drive folder...")
    existing_drive = list_drive_existing_files(folder_id, service=service)
    print(f"Currently in Google Drive: {len(existing_drive)} files.")

    local_files = sorted(
        (p for p in local_dir.iterdir() if p.is_file() and p.name.lower().endswith(ARCHIVE_EXTS)),
        key=lambda p: p.name,
        reverse=True,
    )
    print(f"Found {len(local_files)} local archive files in {local_dir.resolve()}.")

    to_upload = []
    skipped = 0
    invalid = []
    size_warn = []

    for p in local_files:
        local_size = p.stat().st_size
        if p.name in existing_drive:
            drive_size = existing_drive[p.name]["size"]
            if drive_size > 0 and drive_size != local_size:
                size_warn.append((p.name, local_size, drive_size))
            skipped += 1
            continue
        hdr_ok, hdr_msg = check_archive_header(p)
        if not hdr_ok:
            invalid.append((p.name, hdr_msg))
            continue
        to_upload.append(p)

    total_up_gb = sum(p.stat().st_size for p in to_upload) / (1024 ** 3)
    print(
        f"Plan: upload={len(to_upload)} files ({total_up_gb:.2f} GB) | "
        f"skip_existing={skipped} | skip_invalid={len(invalid)}"
    )
    if size_warn:
        print(f"[WARN] {len(size_warn)} existing Drive files differ in size from local:")
        for name, lsz, dsz in size_warn[:20]:
            print(f"  - {name}: local={lsz:,} B vs drive={dsz:,} B")
    if invalid:
        print("[WARN] Skipped invalid local archives:")
        for name, msg in invalid:
            print(f"  - {name}: {msg}")

    ok_count = 0
    fail_list = []
    for idx, p in enumerate(to_upload, 1):
        size_mb = p.stat().st_size / (1024 * 1024)
        print(f"[{idx}/{len(to_upload)}] Uploading {p.name} ({size_mb:.1f} MB) via 8 MB resumable API...")
        try:
            upload_to_gdrive(
                p,
                folder_id,
                service=service,
                skip_existing_check=True,
                show_progress=(size_mb >= 50.0),
                retries=3,
            )
            ok_count += 1
        except Exception as exc:
            print(f"  [WARN] Failed {p.name}: {exc}")
            fail_list.append((p.name, str(exc)))

    print(f"\nUPLOAD DONE: uploaded={ok_count}, skipped={skipped}, failed={len(fail_list)}")
    if fail_list:
        print("Failed items (re-run the exact same --upload-dir command to resume):")
        for name, err in fail_list:
            print(f"  - {name}: {err}")
        return 1
    return 0


def diff_local_vs_drive(local_dir: pathlib.Path, folder_id: str) -> int:
    """Read-only byte-level diff between local archive folder and remote Google Drive folder."""
    from googleapiclient.discovery import build

    if not local_dir.exists() or not local_dir.is_dir():
        raise RuntimeError(f"Directory does not exist: {local_dir}")

    creds = get_gdrive_credentials()
    service = build("drive", "v3", credentials=creds, cache_discovery=False)

    print("Listing remote files in Google Drive folder (read-only)...")
    drive_all = list_drive_existing_files(folder_id, service=service)
    drive_archives = {k: v for k, v in drive_all.items() if k.lower().endswith(ARCHIVE_EXTS)}

    local_archives = {
        p.name: p.stat().st_size
        for p in local_dir.iterdir()
        if p.is_file() and p.name.lower().endswith(ARCHIVE_EXTS)
    }

    matched = []
    size_mismatch = []
    local_only = []
    drive_only = []

    for name, lsz in sorted(local_archives.items()):
        if name not in drive_archives:
            local_only.append((name, lsz))
        else:
            dsz = int(drive_archives[name].get("size") or 0)
            if dsz > 0 and dsz != lsz:
                size_mismatch.append((name, lsz, dsz))
            else:
                matched.append((name, lsz))

    for name, info in sorted(drive_archives.items()):
        if name not in local_archives:
            drive_only.append((name, int(info.get("size") or 0)))

    local_total = sum(local_archives.values())
    drive_total = sum(int(v.get("size") or 0) for v in drive_archives.values())
    pending_bytes = sum(sz for _, sz in local_only)
    matched_bytes = sum(sz for _, sz in matched)
    pct_files = (len(matched) / len(local_archives) * 100.0) if local_archives else 100.0
    pct_bytes = (matched_bytes / local_total * 100.0) if local_total else 100.0

    print("\n============= LOCAL vs GOOGLE DRIVE DIFF =============")
    print(f"Local folder        : {local_dir.resolve()}")
    print(f"Local archives      : {len(local_archives)} files ({local_total / (1024 ** 3):.2f} GB)")
    print(f"Google Drive        : {len(drive_archives)} files ({drive_total / (1024 ** 3):.2f} GB)")
    print(f"Sync progress       : {pct_files:.1f}% files | {pct_bytes:.1f}% bytes")
    print(f"  [OK] Exact match  : {len(matched)} files ({matched_bytes / (1024 ** 3):.2f} GB)")
    print(f"  [>] Local only    : {len(local_only)} files ({pending_bytes / (1024 ** 3):.2f} GB pending upload)")
    print(f"  [<] Drive only    : {len(drive_only)} files")
    print(f"  [!] Size mismatch : {len(size_mismatch)} files")

    if size_mismatch:
        print("\n--- Size Mismatch (incomplete / different version) ---")
        for name, lsz, dsz in size_mismatch:
            print(f"  - {name} | local={lsz:,} B vs drive={dsz:,} B")

    if local_only:
        print(f"\n--- Local Only (not yet in Google Drive, showing up to 30 of {len(local_only)}) ---")
        for name, sz in local_only[:30]:
            print(f"  - {name} ({sz / (1024 * 1024):.1f} MB)")
        if len(local_only) > 30:
            print(f"  ... and {len(local_only) - 30} more")

    if drive_only:
        print(f"\n--- Drive Only (not in local folder, showing up to 30 of {len(drive_only)}) ---")
        for name, sz in drive_only[:30]:
            print(f"  - {name} ({sz / (1024 * 1024):.1f} MB)")
        if len(drive_only) > 30:
            print(f"  ... and {len(drive_only) - 30} more")

    if not local_only and not drive_only and not size_mismatch:
        print("\nRESULT: 100% IN SYNC! Local and Google Drive archives match completely.")
        return 0
    print("\nRESULT: NOT YET FULLY SYNCED.")
    return 1


def print_inventory(token: str, filesets: list[dict], folder_id: str):
    from concurrent.futures import ThreadPoolExecutor

    archives = [
        f
        for f in filesets
        if f["format"] in {"RAR", "7Z", "ZIP"} and "Delete" not in f["title"]
    ]
    print(f"Total filesets in category 051: {len(filesets)} (archives excluding Delete-Infor: {len(archives)})")
    print("Probing file sizes (2 threads, 3 retries)...")

    with ThreadPoolExecutor(max_workers=2) as pool:
        probed = list(pool.map(lambda fs: probe_fileset_info(token, fs, retries=3), archives))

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
    verify_dir_raw = ""
    upload_dir_raw = ""
    diff_drive_raw = ""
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
        elif a == "--verify-dir" and i + 1 < len(args):
            verify_dir_raw = args[i + 1].strip()
            i += 1
        elif a.startswith("--verify-dir="):
            verify_dir_raw = a.split("=", 1)[1].strip()
        elif a == "--upload-dir" and i + 1 < len(args):
            upload_dir_raw = args[i + 1].strip()
            i += 1
        elif a.startswith("--upload-dir="):
            upload_dir_raw = a.split("=", 1)[1].strip()
        elif a == "--diff-drive" and i + 1 < len(args):
            diff_drive_raw = args[i + 1].strip()
            i += 1
        elif a.startswith("--diff-drive="):
            diff_drive_raw = a.split("=", 1)[1].strip()
        elif a and not a.startswith("-"):
            target_fs_id = a
        i += 1

    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()

    if diff_drive_raw:
        if not folder_id:
            raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable for --diff-drive.")
        rc = diff_local_vs_drive(pathlib.Path(diff_drive_raw).expanduser(), folder_id)
        if rc != 0:
            sys.exit(rc)
        return

    if upload_dir_raw:
        if not folder_id:
            raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable for --upload-dir.")
        rc = upload_local_dir(pathlib.Path(upload_dir_raw).expanduser(), folder_id)
        if rc != 0:
            sys.exit(rc)
        return

    download_dir = pathlib.Path(download_dir_raw).expanduser() if download_dir_raw else None
    verify_dir = pathlib.Path(verify_dir_raw).expanduser() if verify_dir_raw else None
    if not download_dir and not verify_dir and not folder_id and mode != "list":
        raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable (or pass --download-dir / --verify-dir).")

    token = get_bearer_token()
    filesets = list_judgment_filesets(token)
    print(f"Found {len(filesets)} filesets in category 051.")

    if verify_dir:
        rc = verify_local_dir(token, filesets, verify_dir)
        if rc != 0:
            sys.exit(rc)
        return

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
            expected_size = int(probed.get("size_bytes") or 0)
            if expected_name and (download_dir / expected_name).exists():
                local_path = download_dir / expected_name
                local_size = local_path.stat().st_size
                hdr_ok, _ = check_archive_header(local_path)
                if local_size > 0 and hdr_ok and (expected_size == 0 or local_size == expected_size):
                    print(f"[{idx}/{len(targets)}] Skip (verified): {expected_name}")
                    skip_count += 1
                    continue
                print(
                    f"[{idx}/{len(targets)}] Re-downloading incomplete/invalid file: {expected_name} "
                    f"(local={local_size:,} B, expected={expected_size:,} B, header_ok={hdr_ok})"
                )

            print(f"[{idx}/{len(targets)}] Downloading: id={fs_id} | {chosen['title']} ({chosen['format']})")
            try:
                downloaded, skipped = download_fileset(
                    token, fs_id, download_dir, fallback_name, skip_if_exists=False, retries=3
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
