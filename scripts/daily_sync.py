#!/usr/bin/env python3
"""
LexCite daily incremental sync (item 17, Daily_Sync_Design.md).

Runs nightly as a Cloud Run Job (asia-east1), triggered by Cloud Scheduler:
  1. Auth (3 attempts, 60 s apart)
  2. JList -> change list of D-7 (dates may come as YYYY-M-D; several days are accepted)
  3. JDoc for every JID, unfinished JIDs from earlier nights first; throttled; stops
     before --stop-at (default 05:50 Asia/Taipei) and keeps the rest for the next night
  4. Writes to Google Drive LexCite/sync/ (the local build_parquet.py is the only
     Parquet writer):
       sync/daily/jlist-YYYYMMDD-<run_id>.jsonl.gz   one JDoc result per line
       sync/tombstones/YYYYMMDD-<run_id>.jsonl       removed JIDs (no judgment content)
       sync/sync_log/YYYYMMDD-<run_id>.json          run summary
       sync/pending/pending.json                     JIDs to retry next night
     Every file except pending.json is written once and never modified.
  5. Adds new JIDs to / removes deleted JIDs from Drive jid_index/<roc_year>.txt.gz

Exit codes (item 18: Cloud Monitoring alerts on any non-zero exit):
  0 done (scattered JDoc errors are retried next night and logged, not alerted)
  1 Auth/JList failed   2 JList returned no JIDs
  3 work left unattempted (05:50 deadline or --limit), or JDoc error rate above 10%

Logs contain counts only, never judgment text.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import pathlib
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Protocol

from process_deletions import (
    AUTH_URL,
    CST,
    JDOC_URL,
    detect_jdoc_removal,
    is_valid_jid,
    normalize_jid,
    post_json,
)

JLIST_URL = "https://data.judicial.gov.tw/jdg/api/JList"
SYNC_FOLDER = "sync"
MAX_ATTEMPTS = 3  # a JID that fails JDoc on 3 nights is logged as failed and dropped
# Scattered JDoc errors are normal: the API returns a .NET NullReferenceException message for
# some judgments (seen 2026-12-15: ~2% of a 60-JID sample, mostly ILDM). They are retried and
# logged, but only an error rate above this share makes the run fail (alert).
MAX_ERROR_RATE = 0.10

EXIT_OK, EXIT_API_FAILED, EXIT_EMPTY_LIST, EXIT_INCOMPLETE = 0, 1, 2, 3


# ---------- storage ----------


class Store(Protocol):
    def create(self, subdir: str, name: str, content: bytes) -> None: ...
    def read(self, subdir: str, name: str) -> bytes | None: ...
    def put(self, subdir: str, name: str, content: bytes) -> None: ...


class LocalStore:
    """Directory-backed store with the same layout as Drive (tests and local dry runs)."""

    def __init__(self, root: pathlib.Path):
        self.root = root

    def create(self, subdir: str, name: str, content: bytes) -> None:
        path = self.root / subdir / name
        if path.exists():
            raise FileExistsError(f"{subdir}/{name} already exists; sync files are write-once.")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def read(self, subdir: str, name: str) -> bytes | None:
        path = self.root / subdir / name
        return path.read_bytes() if path.is_file() else None

    def put(self, subdir: str, name: str, content: bytes) -> None:
        path = self.root / subdir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(path)


class DriveStore:
    """Google Drive store under GDRIVE_FOLDER_ID (OAuth, same credentials as opendata_sync.py)."""

    RETRIES = 4
    RETRY_WAIT = 10.0

    def __init__(self, folder_id: str, service=None, service_factory=None, sleep_fn=time.sleep):
        from build_jid_index import build_drive_service

        self._factory = service_factory or build_drive_service
        self.service = service or self._factory()
        self.folder_id = folder_id
        self._folders: dict[str, str] = {}
        self._files: dict[str, dict[str, str]] = {}
        self._sleep = sleep_fn

    def _retry(self, what: str, fn, subdir: str | None = None):
        """
        Run one Drive call; on a network error rebuild the client and try again.
        2026-12-15: after ~5 hours of JDoc work the first upload hit a stale connection
        (BrokenPipeError) and the whole night's results were lost.
        """
        for attempt in range(1, self.RETRIES + 1):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001 - network and API errors alike
                if attempt == self.RETRIES:
                    raise
                print(f"[Drive] {what} failed ({type(exc).__name__}); retry {attempt}/{self.RETRIES - 1}", file=sys.stderr, flush=True)
                self._sleep(self.RETRY_WAIT * attempt)
                self.service = self._factory()
                if subdir is not None:
                    self._files.pop(subdir, None)  # re-list: the failed call may have gone through

    def _folder(self, subdir: str) -> str:
        from build_jid_index import ensure_drive_subfolder

        if subdir not in self._folders:
            parent = self.folder_id
            for part in subdir.split("/"):
                parent = ensure_drive_subfolder(self.service, parent, part)
            self._folders[subdir] = parent
        return self._folders[subdir]

    def _listing(self, subdir: str) -> dict[str, str]:
        from build_jid_index import list_drive_index_files

        if subdir not in self._files:
            self._files[subdir] = list_drive_index_files(self.service, self._folder(subdir))
        return self._files[subdir]

    def create(self, subdir: str, name: str, content: bytes) -> None:
        from build_jid_index import upsert_drive_bytes

        if name in self._retry(f"list {subdir}", lambda: self._listing(subdir), subdir):
            raise FileExistsError(f"{subdir}/{name} already exists; sync files are write-once.")
        tries = {"n": 0}

        def upload():
            tries["n"] += 1
            listing = self._listing(subdir)
            if tries["n"] > 1 and name in listing:
                return  # an earlier attempt did reach Drive
            upsert_drive_bytes(self.service, self._folder(subdir), listing, name, content, "application/octet-stream")

        self._retry(f"create {subdir}/{name}", upload, subdir)

    def read(self, subdir: str, name: str) -> bytes | None:
        from build_jid_index import download_drive_bytes

        def get():
            file_id = self._listing(subdir).get(name)
            return download_drive_bytes(self.service, file_id) if file_id else None

        return self._retry(f"read {subdir}/{name}", get, subdir)

    def put(self, subdir: str, name: str, content: bytes) -> None:
        from build_jid_index import upsert_drive_bytes

        self._retry(
            f"put {subdir}/{name}",
            lambda: upsert_drive_bytes(self.service, self._folder(subdir), self._listing(subdir), name, content, "application/octet-stream"),
            subdir,
        )


# ---------- API ----------


def judicial_credentials() -> tuple[str, str]:
    user = (os.environ.get("JUDICIAL_API_USER") or os.environ.get("judicialid") or os.environ.get("OPENDATA_USER") or "").strip()
    pwd = (
        os.environ.get("JUDICIAL_API_PASSWORD") or os.environ.get("judicialpasswd") or os.environ.get("OPENDATA_PWD") or ""
    ).strip()
    if not user or not pwd:
        raise RuntimeError("Missing JUDICIAL_API_USER / JUDICIAL_API_PASSWORD (or OPENDATA_USER / OPENDATA_PWD).")
    return user, pwd


def default_auth() -> str:
    user, pwd = judicial_credentials()
    res = post_json(AUTH_URL, {"user": user, "password": pwd})
    token = res.get("Token") or res.get("token")
    if not token:
        raise RuntimeError(f"Auth failed: {res.get('error', 'unknown error')}")
    return str(token)


def default_jlist(token: str):
    return post_json(JLIST_URL, {"token": token}, timeout=120)


def default_jdoc(token: str, jid: str) -> dict:
    return post_json(JDOC_URL, {"token": token, "j": jid}, timeout=60)


def normalize_date(raw: str) -> str:
    """'2026-12-7' / '2026/12/07' -> '2026-12-07'."""
    parts = str(raw).replace("/", "-").strip().split("-")
    if len(parts) != 3:
        raise ValueError(f"Unexpected JList date: {raw!r}")
    y, m, d = (int(p) for p in parts)
    return f"{y:04d}-{m:02d}-{d:02d}"


def parse_jlist(resp) -> list[tuple[str, list[str]]]:
    """Return [(YYYY-MM-DD, [jid, ...]), ...]; accepts one object or a list of objects."""
    if isinstance(resp, dict):
        if resp.get("error"):
            raise RuntimeError(f"JList error: {resp['error']}")
        resp = [resp]
    if not isinstance(resp, list):
        raise RuntimeError(f"Unexpected JList response type: {type(resp).__name__}")
    out = []
    for day in resp:
        date = normalize_date(day.get("date", ""))
        jids = [normalize_jid(j) for j in day.get("list") or [] if is_valid_jid(normalize_jid(str(j)))]
        out.append((date, jids))
    return out


def to_record(jid: str, change_date: str, resp: dict, fetched_at: str) -> dict:
    """JDoc response -> monthly-package field names, plus sync metadata."""
    jfullx = resp.get("JFULLX") if isinstance(resp.get("JFULLX"), dict) else {}
    return {
        "JID": normalize_jid(str(resp.get("JID") or jid)),
        "JYEAR": resp.get("JYEAR"),
        "JCASE": resp.get("JCASE"),
        "JNO": resp.get("JNO"),
        "JDATE": resp.get("JDATE"),
        "JTITLE": resp.get("JTITLE"),
        "JFULL": jfullx.get("JFULLCONTENT", ""),
        "JPDF": jfullx.get("JFULLPDF", ""),
        "JFULLTYPE": jfullx.get("JFULLTYPE", ""),
        "ATTACHMENTS": [
            {"TITLE": a.get("TITLE"), "URL": a.get("URL")} for a in resp.get("ATTACHMENTS") or [] if isinstance(a, dict)
        ],
        "change_date": change_date,
        "fetched_at": fetched_at,
    }


# ---------- jid_index ----------


def update_jid_index(store: Store, added: set[str], removed: set[str]) -> dict:
    """Add new / drop removed JIDs in jid_index/<roc_year>.txt.gz (same format as build_jid_index.py)."""
    from build_jid_index import encode_gz_jids, parse_gz_jids

    by_year: dict[str, tuple[set[str], set[str]]] = {}
    for jid in added:
        by_year.setdefault(jid.split(",")[1], (set(), set()))[0].add(jid)
    for jid in removed:
        by_year.setdefault(jid.split(",")[1], (set(), set()))[1].add(jid)
    changed = {}
    for year, (add, rem) in sorted(by_year.items()):
        name = f"{int(year)}.txt.gz"
        raw = store.read("jid_index", name)
        current = parse_gz_jids(raw) if raw else set()
        new = (current | add) - rem
        if new != current:
            store.put("jid_index", name, encode_gz_jids(new))
            changed[name] = len(new) - len(current)
    return changed


# ---------- main flow ----------


def run_sync(
    store: Store,
    auth_fn: Callable[[], str] = default_auth,
    jlist_fn: Callable[[str], object] = default_jlist,
    jdoc_fn: Callable[[str, str], dict] = default_jdoc,
    now_fn: Callable[[], datetime] = lambda: datetime.now(CST),
    sleep_fn: Callable[[float], None] = time.sleep,
    stop_at: str = "05:50",
    throttle_seconds: float = 0.5,
    auth_retries: int = 3,
    auth_retry_wait: float = 60.0,
    force: bool = False,
    update_index: bool = True,
    limit: int = 0,
    checkpoint_every: int = 500,
    checkpoint_minutes: float = 20.0,
) -> tuple[int, dict]:
    started = now_fn()
    if not force and not (0 <= started.hour < 6):
        raise RuntimeError(f"JList/JDoc are only served 00:00-06:00 CST (now {started:%H:%M}). Use --force for tests.")
    h, m = (int(x) for x in stop_at.split(":"))
    deadline = started.replace(hour=h, minute=m, second=0, microsecond=0)
    if deadline <= started:
        deadline += timedelta(days=1)

    run_id = f"{started:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    log: dict = {"run_id": run_id, "started_at": started.isoformat(), "status": "running"}

    def finish(code: int, status: str, **extra) -> tuple[int, dict]:
        log.update(extra, status=status, exit_code=code, finished_at=now_fn().isoformat())
        store.create(f"{SYNC_FOLDER}/sync_log", f"{started:%Y%m%d}-{run_id}.json", json.dumps(log, ensure_ascii=False, indent=2).encode("utf-8"))
        return code, log

    # 1. Auth
    token = None
    for attempt in range(1, auth_retries + 1):
        try:
            token = auth_fn()
            break
        except Exception as exc:  # noqa: BLE001 - any failure is retried, then reported
            log.setdefault("auth_errors", []).append(f"attempt {attempt}: {type(exc).__name__}")
            if attempt < auth_retries:
                sleep_fn(auth_retry_wait)
    if not token:
        return finish(EXIT_API_FAILED, "auth_failed")

    # 2. JList
    try:
        days = parse_jlist(jlist_fn(token))
    except Exception as exc:  # noqa: BLE001
        return finish(EXIT_API_FAILED, "jlist_failed", error=f"{type(exc).__name__}: {exc}"[:300])
    log["jlist"] = [{"date": d, "count": len(j)} for d, j in days]

    # 3. Queue: pending from earlier nights first; a JID seen again keeps its latest change date.
    raw_pending = store.read(f"{SYNC_FOLDER}/pending", "pending.json")
    pending = json.loads(raw_pending) if raw_pending else []
    queue: dict[str, dict] = {}
    for item in pending:
        queue[item["jid"]] = {"jid": item["jid"], "change_date": item["change_date"], "attempts": int(item.get("attempts", 0))}
    for date, jids in days:
        for jid in jids:
            prev = queue.get(jid)
            if prev is None or date >= prev["change_date"]:
                queue[jid] = {"jid": jid, "change_date": date, "attempts": prev["attempts"] if prev else 0}
    log["pending_in"] = len(pending)
    jlist_empty = not any(j for _, j in days)  # possible API problem: alert even if pending work remains
    if jlist_empty and not queue:
        return finish(EXIT_EMPTY_LIST, "jlist_empty")

    records: dict[str, list[dict]] = {}
    tombstones: list[dict] = []
    retry: list[dict] = []
    untouched = 0
    failed: list[str] = []
    errors: dict[str, int] = {}
    items = list(queue.values())
    if limit > 0:  # trial runs: the rest goes to pending untouched
        rest = items[limit:]  # empty when the limit is at or above the queue length
        retry.extend(rest)
        untouched += len(rest)
        items = items[:limit]
    done = 0
    parts = 0
    totals = {"succeeded": 0, "removed": 0, "added": set(), "gone": set()}
    last_flush = now_fn()

    def flush(left: list[dict]) -> None:
        """
        Write what has been fetched so far as write-once part files and save the pending list
        (retries + items not yet tried), so a crash or kill later in the night loses at most
        one checkpoint's work. Frees the memory held by the records.
        """
        nonlocal parts, last_flush
        if records or tombstones:
            parts += 1
        for date, recs in sorted(records.items()):
            buf = io.BytesIO()
            with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
                for r in recs:
                    gz.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
            store.create(f"{SYNC_FOLDER}/daily", f"jlist-{date.replace('-', '')}-{run_id}-p{parts:02d}.jsonl.gz", buf.getvalue())
            totals["succeeded"] += len(recs)
            totals["added"].update(r["JID"] for r in recs)
        if tombstones:
            body = "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tombstones).encode("utf-8")
            store.create(f"{SYNC_FOLDER}/tombstones", f"{started:%Y%m%d}-{run_id}-p{parts:02d}.jsonl", body)
            totals["removed"] += len(tombstones)
            totals["gone"].update(t["jid"] for t in tombstones)
        records.clear()
        tombstones.clear()
        store.put(f"{SYNC_FOLDER}/pending", "pending.json", json.dumps(retry + left, ensure_ascii=False).encode("utf-8"))
        last_flush = now_fn()

    for i, item in enumerate(items):
        fetched = sum(len(r) for r in records.values()) + len(tombstones)
        if i and (
            (checkpoint_every and fetched >= checkpoint_every)
            or now_fn() - last_flush >= timedelta(minutes=checkpoint_minutes)
        ):
            flush(items[i:])
        if now_fn() >= deadline:
            retry.extend(items[i:])  # not attempted tonight: attempts unchanged
            untouched += len(items) - i
            log["stopped_at_deadline"] = True
            break
        if done and throttle_seconds > 0:
            sleep_fn(throttle_seconds)
        done += 1
        jid = item["jid"]
        try:
            resp = jdoc_fn(token, jid)
            removed, _ = detect_jdoc_removal(resp)
            if removed:
                tombstones.append({"jid": jid, "source": "jdoc", "detected_at": now_fn().isoformat()})
            elif not isinstance(resp, dict) or resp.get("error") or not resp.get("JFULLX"):
                msg = str(resp.get("error") or "no JFULLX") if isinstance(resp, dict) else type(resp).__name__
                raise RuntimeError(f"api: {msg[:60]}")
            else:
                records.setdefault(item["change_date"], []).append(to_record(jid, item["change_date"], resp, now_fn().isoformat()))
        except Exception as exc:  # noqa: BLE001 - retried next night
            reason = str(exc) if str(exc).startswith("api: ") else f"exception: {type(exc).__name__}"
            errors[reason] = errors.get(reason, 0) + 1
            item = {**item, "attempts": item["attempts"] + 1, "last_error": reason}
            (failed.append(jid) if item["attempts"] >= MAX_ATTEMPTS else retry.append(item))

    # 4. Write the last part, then the pending list (retries and untouched items only).
    flush([])

    # 5. jid_index
    if update_index:
        log["jid_index_changes"] = update_jid_index(store, totals["added"], totals["gone"])

    log.update(
        queued=len(queue),
        attempted=done,
        parts=parts,
        succeeded=totals["succeeded"],
        removed=totals["removed"],
        errors=errors,
        failed_permanently=len(failed),
        failed_jids=failed,  # JIDs only, no content
        pending_out=len(retry),
    )
    error_count = sum(errors.values())
    if untouched:
        return finish(EXIT_INCOMPLETE, "incomplete")
    if done and error_count / done > MAX_ERROR_RATE:
        return finish(EXIT_INCOMPLETE, "high_error_rate")
    if jlist_empty:
        return finish(EXIT_EMPTY_LIST, "jlist_empty")
    return finish(EXIT_OK, "ok_with_errors" if (error_count or failed) else "ok")


def main(argv: list[str] | None = None) -> int:
    from opendata_sync import load_local_env

    load_local_env()
    # Second guard: any socket opened without its own timeout (Drive, OAuth refresh) gives up
    # after 3 minutes instead of hanging the whole night.
    import socket

    socket.setdefaulttimeout(180)
    parser = argparse.ArgumentParser(description="LexCite nightly JList + JDoc sync to Google Drive.")
    parser.add_argument("--local-dir", type=pathlib.Path, help="Write to this directory instead of Google Drive (dry runs).")
    parser.add_argument("--stop-at", default="05:50", help="Stop starting new JDoc calls at this CST time (default 05:50).")
    parser.add_argument("--throttle", type=float, default=0.5, help="Seconds between JDoc calls (default 0.5).")
    parser.add_argument("--no-index", action="store_true", help="Do not update jid_index.")
    parser.add_argument("--force", action="store_true", help="Skip the 00:00-06:00 service-window check (tests only).")
    parser.add_argument("--limit", type=int, default=0, help="Trial runs: fetch at most N JIDs; the rest stay pending.")
    args = parser.parse_args(argv)

    if args.local_dir:
        store: Store = LocalStore(args.local_dir)
    else:
        folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
        if not folder_id:
            raise RuntimeError("Missing GDRIVE_FOLDER_ID.")
        store = DriveStore(folder_id)
    code, log = run_sync(store, stop_at=args.stop_at, throttle_seconds=args.throttle, force=args.force, update_index=not args.no_index, limit=args.limit)
    summary = {k: log.get(k) for k in ("run_id", "status", "jlist", "pending_in", "queued", "attempted", "succeeded", "removed", "errors", "failed_permanently", "pending_out")}
    print("SYNC_SUMMARY " + json.dumps(summary, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
