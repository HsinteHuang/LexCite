"""
Read-only inventory of LexCite Google Drive folder.

Lists monthly court judgment archives (.rar/.7z/.zip) stored in GDRIVE_FOLDER_ID,
summarizes counts and total GB by year, detects missing months, and estimates
GCP BigQuery storage costs based on the actual total size.

Supports GITHUB_STEP_SUMMARY when running inside GitHub Actions.
"""

from __future__ import annotations

import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone

from opendata_sync import get_gdrive_credentials, load_local_env

ARCHIVE_EXTS = (".rar", ".7z", ".zip")
YYYYMM_RE = re.compile(r"(19\d{2}|20\d{2})(0[1-9]|1[0-2])")


def list_all_folder_files(folder_id: str) -> list[dict]:
    from googleapiclient.discovery import build

    creds = get_gdrive_credentials()
    service = build("drive", "v3", credentials=creds, cache_discovery=False)

    files: list[dict] = []
    page_token = None
    while True:
        resp = (
            service.files()
            .list(
                q=f"'{folder_id}' in parents and trashed = false",
                fields="nextPageToken, files(name, mimeType, size, modifiedTime)",
                pageSize=1000,
                pageToken=page_token,
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
            )
            .execute()
        )
        files.extend(resp.get("files", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return files


def fmt_gb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 3):.2f} GB"


def fmt_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 2):.1f} MB"


def build_report(files: list[dict], show_all: bool = False) -> str:
    archives: list[dict] = []
    others: list[dict] = []

    for f in files:
        name = f.get("name", "")
        size = int(f.get("size") or 0)
        entry = {
            "name": name,
            "size": size,
            "mimeType": f.get("mimeType", ""),
            "modifiedTime": f.get("modifiedTime", ""),
        }
        if name.lower().endswith(ARCHIVE_EXTS):
            m = YYYYMM_RE.search(name)
            entry["year"] = m.group(1) if m else "Unknown"
            entry["month"] = m.group(2) if m else ""
            entry["yyyymm"] = f"{m.group(1)}{m.group(2)}" if m else ""
            archives.append(entry)
        else:
            others.append(entry)

    archives.sort(key=lambda x: (x["yyyymm"] or "999999", x["name"]))
    others.sort(key=lambda x: x["name"])

    archive_bytes = sum(x["size"] for x in archives)
    other_bytes = sum(x["size"] for x in others)
    total_bytes = archive_bytes + other_bytes

    valid_months = sorted({x["yyyymm"] for x in archives if x["yyyymm"]})
    earliest = valid_months[0] if valid_months else "-"
    latest = valid_months[-1] if valid_months else "-"

    by_year: dict[str, list[dict]] = defaultdict(list)
    for a in archives:
        by_year[a["year"]].append(a)

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines: list[str] = []
    lines.append("# LexCite Google Drive 容量盤點報表")
    lines.append("")
    lines.append(f"- **盤點時間**：`{now_utc}`")
    lines.append(f"- **資料夾總檔案數**：`{len(files)}`（壓縮月包 `{len(archives)}` 筆，其他檔案 `{len(others)}` 筆）")
    lines.append(f"- **月包時間範圍**：`{earliest}` ～ `{latest}`（涵蓋不重複月份 `{len(valid_months)}` 個月）")
    lines.append(f"- **壓縮月包總容量**：**`{fmt_gb(archive_bytes)}`**（`{fmt_mb(archive_bytes)}`）")
    lines.append(f"- **其他檔案容量**：`{fmt_mb(other_bytes)}`")
    lines.append(f"- **資料夾合計容量**：`{fmt_gb(total_bytes)}`")
    lines.append("")

    # Yearly breakdown
    lines.append("## 依年份統計")
    lines.append("")
    lines.append("| 年份 | 檔案數 | 月份覆蓋 | 合計容量 | 缺漏月份 |")
    lines.append("| :--- | ---: | ---: | ---: | :--- |")
    for year in sorted(by_year.keys()):
        items = by_year[year]
        y_bytes = sum(x["size"] for x in items)
        months_present = sorted({x["month"] for x in items if x["month"]})
        if year.isdigit():
            expected = [f"{m:02d}" for m in range(1, 13)]
            missing = [m for m in expected if m not in months_present]
            missing_str = ", ".join(missing) if missing else "無"
        else:
            missing_str = "-"
        lines.append(
            f"| {year} | {len(items)} | {len(months_present)}/12 | {fmt_gb(y_bytes)} ({fmt_mb(y_bytes)}) | {missing_str} |"
        )
    lines.append("")

    # BigQuery estimate based on actual archive size
    archive_gib = archive_bytes / (1024 ** 3)
    est_logical_gib = archive_gib * 6.0
    est_physical_gib = archive_gib * 1.5
    billable_logical = max(0.0, est_logical_gib - 10.0)
    billable_physical = max(0.0, est_physical_gib - 10.0)
    usd_to_twd = 32.5

    lines.append("## BigQuery 儲存費推估（依實際已同步月包容量）")
    lines.append("")
    lines.append(
        f"> 推估係數：未壓縮 JSON（Logical）約為 `.rar` 的 `6x`（約 `{est_logical_gib:.1f} GiB`）；"
        f"BigQuery 實體壓縮（Physical）約為 `.rar` 的 `1.5x`（約 `{est_physical_gib:.1f} GiB`）；已扣每月 `10 GiB` 免費額度。"
    )
    lines.append("")
    lines.append("| 計費模式 | 推估計費容量 | 前 90 天活躍儲存 / 月 | 90 天後長期儲存 / 月 |")
    lines.append("| :--- | ---: | ---: | ---: |")
    lines.append(
        f"| Logical（預設） | {billable_logical:.1f} GiB | "
        f"${billable_logical * 0.02:.2f} (約 NT${billable_logical * 0.02 * usd_to_twd:.0f}) | "
        f"${billable_logical * 0.01:.2f} (約 NT${billable_logical * 0.01 * usd_to_twd:.0f}) |"
    )
    lines.append(
        f"| **Physical（推薦）** | **{billable_physical:.1f} GiB** | "
        f"**${billable_physical * 0.04:.2f} (約 NT${billable_physical * 0.04 * usd_to_twd:.0f})** | "
        f"**${billable_physical * 0.02:.2f} (約 NT${billable_physical * 0.02 * usd_to_twd:.0f})** |"
    )
    lines.append("")

    if others:
        lines.append("## 其他非壓縮檔清單")
        lines.append("")
        for o in others[:50]:
            lines.append(f"- `{o['name']}` — {fmt_mb(o['size'])}（修改時間：`{o['modifiedTime']}`）")
        if len(others) > 50:
            lines.append(f"- ... 其餘 {len(others) - 50} 筆略")
        lines.append("")

    if show_all and archives:
        lines.append("## 完整壓縮月包清單")
        lines.append("")
        lines.append("| # | 檔名 | 容量 | 最後修改時間 |")
        lines.append("| ---: | :--- | ---: | :--- |")
        for idx, a in enumerate(archives, 1):
            lines.append(f"| {idx} | `{a['name']}` | {fmt_mb(a['size'])} | `{a['modifiedTime']}` |")
        lines.append("")

    return "\n".join(lines)


def main():
    load_local_env()
    folder_id = os.environ.get("GDRIVE_FOLDER_ID", "").strip()
    if not folder_id:
        raise RuntimeError("Missing GDRIVE_FOLDER_ID environment variable.")

    show_all = os.environ.get("SHOW_ALL_FILES", "").strip().lower() in {"1", "true", "yes"}
    if "--all" in sys.argv[1:]:
        show_all = True

    files = list_all_folder_files(folder_id)
    report = build_report(files, show_all=show_all)
    print(report)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")


if __name__ == "__main__":
    main()
