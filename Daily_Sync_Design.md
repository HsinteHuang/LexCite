# 裁判書每日增量同步設計（JList + JDoc）

* **制定日期**：2026-12-13
* **目的**：補上 OpenData 月包發布前的資料落差，並履行官方要求的「異動覆蓋」與「移除刪除」義務。
* **依據**：[司法院裁判書開放 API 規格說明（114.08.22）](https://opendata.judicial.gov.tw/api/Newses/42/file)、[司法院資料開放平臺 開發指引](https://opendata.judicial.gov.tw/DevelopmentGuide)
* **相關文件**：`DuckDB_table.md`（Parquet 儲存架構）、`Citation_Verify_Rules.md`（引用核對）

---

## 一、現況與落差

| 來源 | 涵蓋範圍（2026-12-13） | 限制 |
| :--- | :--- | :--- |
| OpenData 月包（類別 051） | 1996/01～**2026/09**（369 檔，Drive 已全數同步） | 發布約落後 1.5～2 個月（202609 於 2026-11-16 發布），且會再出 `Update` 版 |
| `JList` 異動清單 | 只回傳**呼叫日 7 天前那一天**的異動 JID | 每日 00:00～06:00；漏跑一天即永久缺該日清單 |
| `JDoc` 單筆全文 | 任意 JID | 每日 00:00～06:00；必須已知完整 6 段 JID |
| 裁判書查詢網站（FJUD） | 即時 | 有機器人防護，程式不可直接抓取 |

**落差**：2026/10/01 至今。其中 **2026/10/01～啟用日前 7 天** 無法以 `JList` 補回，只能等 202610、202611 月包；個案可用 `JDoc` 單筆補。

---

## 二、官方 API 重點（摘自規格說明）

| API | 方法 | 輸入 | 輸出 | 備註 |
| :--- | :--- | :--- | :--- | :--- |
| `https://data.judicial.gov.tw/jdg/api/Auth` | POST | `{"user","password"}`（資料開放平臺帳密） | `{"Token"}` 或 `{"error":"驗證失敗"}` | Token 有效 **6 小時** |
| `https://data.judicial.gov.tw/jdg/api/JList` | POST | `{"token"}` | `[{"date":"YYYY-MM-DD","list":[jid,…]}]` | 回傳 **7 天前**當日的異動清單 |
| `https://data.judicial.gov.tw/jdg/api/JDoc` | POST | `{"token","j":jid}` | `ATTACHMENTS[]`、`JFULLX{JFULLTYPE,JFULLCONTENT,JFULLPDF}`、`JID`、`JYEAR`、`JCASE`、`JNO`、`JDATE`、`JTITLE` | 移除或不公開時回 `{"error":"查無資料……"}` |

* **服務時間**：每日 **00:00～06:00**（臺灣時間），其餘時間不提供服務。
* **速率限制**：規格未明文規定；官方說明考量頻寬與系統負擔，實作須自行節流。
* **異動規則**：同一 JID 出現在較晚日期的異動清單，應以**較晚取得的內容覆蓋**較早內容。
* **移除規則**：`JDoc` 回「查無資料」時，**應刪除先前取得的內容**，以免損及當事人隱私或權益。

---

## 三、每日流程

```text
Cloud Run Job `lexcite-jdoc-check`（asia-east1；由 Cloud Scheduler 每日 00:30 Asia/Taipei 觸發，`nightly.py` 先做站內公開檢查，再執行以下流程）
  1. Auth → Token（失敗重試 3 次，間隔 1 分鐘）
  2. JList → 取得 D-7 異動清單 {date, list}
  3. 逐筆 JDoc（單執行緒＋每筆間隔，例如 0.5～1 秒；05:50 前未完成者記錄續傳點）
     ├─ 成功 → 寫入 Drive `sync/daily/`（見第四節）
     └─ 「查無資料」→ 寫入 Drive `sync/tombstones/`（見第五節）
  4. 更新 jid_index（含新 JID）
  5. 寫入執行紀錄 Drive `sync/sync_log/`：date、清單筆數、成功／刪除／失敗筆數、是否完成
  6. 未完成或失敗 → 發通知（見第六節）；隔晚優先續傳
```

* **觸發方式（使用者決定，2026-12-14，取代 2026-12-13 的 GitHub Actions 排程）**：由 **Cloud Scheduler** 每日 00:30（`Asia/Taipei`）觸發；**與第 16 項共用 `lexcite-jdoc-check` 的 Job 與排程**（使用者決定，2026-12-14，維持 3 個免費排程），由 `nightly.py` 依序執行；GitHub Actions 只保留 `workflow_dispatch` 手動觸發。判決相關的完整 log 只留在 GCP（不公開）。Job 本身仍須檢查服務時段並於 05:50 前停止。
* **在雲端執行**：家用網路上傳僅 2～3 Mbps，不適合；Cloud Run 位於臺灣區域（`asia-east1`）以避免境外 IP 連線問題（第三方實測曾有境外 IP 逾時情形，未經官方證實）。
* **續傳**：同一晚未抓完的 JID 寫入 Drive `sync/pending/pending.json`，隔晚在新清單之前優先處理。

---

## 四、資料寫入與版本規則

### （一）雲端寫入 Google Drive（使用者決定，2026-12-14）

Cloud Run 讀不到本機的 Parquet（`LEXCITE_PARQUET_DIR`），因此每日資料先寫入 Google Drive 的 LexCite 資料夾（`GDRIVE_FOLDER_ID`，本機即 `LEXCITE_ARCHIVE_DIR`），由 Google 雲端硬碟自動同步到本機，再由本機 `build_parquet.py` 併入 Parquet。**本機是 Parquet 唯一的寫入者**，雲端不直接寫 Parquet，避免兩邊同時改寫同一批檔案。

| Drive 路徑（`LexCite/` 下） | 內容 | 寫入規則 |
| :--- | :--- | :--- |
| `sync/daily/jlist-YYYYMMDD-<run_id>-pNN.jsonl.gz` | 每 500 筆或每 20 分鐘寫一個分段檔（`pNN`），中途被終止最多損失一段，未寫出的項目仍在 `pending.json`。每筆 `JDoc` 成功結果一行。欄位比照月包：`JID`、`JYEAR`、`JCASE`、`JNO`、`JDATE`、`JTITLE`、`JFULL`（＝`JFULLX.JFULLCONTENT`）、`JPDF`（＝`JFULLX.JFULLPDF`）；另加 `JFULLTYPE`、`ATTACHMENTS`（只存網址）、`change_date`（`JList` 的 `date`，轉為 `YYYY-MM-DD`）、`fetched_at` | 每次執行寫新檔，**寫入後不再修改** |
| `sync/tombstones/YYYYMMDD-<run_id>.jsonl` | 每行 `{"jid","source","detected_at"}`，`source` 為 `jdoc` 或 `delete-infor`；**不含裁判內容** | 同上 |
| `sync/sync_log/YYYYMMDD-<run_id>.json` | 執行紀錄（見第六節） | 同上 |
| `sync/pending/pending.json` | 續傳待辦清單 | 唯一可覆寫的檔案，只由 Cloud Run 寫入 |

* **憑證**：沿用 `opendata_sync.py`／`build_jid_index.py` 的 Drive 上傳方式（OAuth，`GDRIVE_OAUTH_JSON` 存於 Secret Manager）。服務帳戶在個人「我的雲端硬碟」沒有儲存空間，不可改用服務帳戶寫入。
* **檔案只增不改**：本機讀取時，雲端硬碟可能尚未同步完成；檔案寫入後不再修改，本機只需處理「新出現的檔案」，不會讀到改到一半的內容。
* **容量**：每日約 3,000 筆、壓縮後約 10 MB 以內。

### （二）本機併入 Parquet

沿用 `DuckDB_table.md` 的 `judgments_fulltext` 結構，新增來源類型：

| 欄位 | 每日增量 | 月包 |
| :--- | :--- | :--- |
| `source_pkg` | 來源檔名 `jlist-YYYYMMDD-<run_id>-pNN`（同一 JList 日期可能分多晚、多段抓完） | `202610`、`202610_Update1` 等 |
| `change_date` *(新增)* | `JList` 回傳的 `date` | 月包發布或 Update 日期 |
| `ingested_at` | 寫入時間 | 寫入時間 |

* **取最新版規則**：同一 `jid` 依 **`change_date DESC, ingested_at DESC`** 取第一筆（官方「後日期覆蓋前日期」）。`judgments_latest` view 需由現行 `pkg_month DESC, ingested_at DESC` 改為此規則。
* **分區**：每日增量依 `change_date` 的年月放入 `pkg_year=<YYYY>/pkg_month=<YYYYMM>/` 下的獨立檔案（例如 `daily-YYYYMMDD.parquet`），**不覆蓋**月包的 `data.parquet`；月包發布後，同期間的每日增量檔可保留（由取最新版規則處理）或於驗證筆數一致後移除。
* **全文為檔案時**：`JFULLTYPE = file` 時，`JFULLCONTENT` 仍有文字，一併存入；`JFULLPDF` 與 `ATTACHMENTS` 只存網址，不下載檔案（避免儲存量暴增），需要時再取。

---

## 五、移除與不公開（法遵，優先實作）

| 來源 | 偵測方式 | 處理 |
| :--- | :--- | :--- |
| 每日 `JDoc` | 回傳「查無資料，本裁判可能未公開或已從系統移除……」 | 加入刪除清單 |
| 月包 | 類別 051 的 `Delete-Infor` 檔案 | 解析後加入刪除清單 |

刪除清單統一寫入 Drive `sync/tombstones/`（雲端）；本機 `build_parquet.py` 每次執行時讀取全部檔案，從 Parquet 剔除（第 17-2 項）。

刪除清單中的每個 `jid` 必須：

1. 自 `judgments_fulltext` 與三張衍生表刪除（或改寫為墓碑列，只留 `jid` 與刪除日期，不留內容）。
2. 自 `jid_index` 移除。
3. **若 LexCite 網站已有該案頁面**（`src/data/cases/<slug>.json`、`public/screenshots/<slug>/`）：下架頁面並刪除截圖。
4. **若為其他案件的引用對象**：保留引用字號（屬引用方判決本身的內容），但移除 `fjudUrl` 直連、`localSlug` 與任何轉錄的原文片段。
5. 記錄於 `deletion_log`（`jid`、偵測來源、偵測日期、處理日期），不記錄裁判內容。

---

## 六、監控

* 每晚寫入 `sync_log`；以下情況發通知（Email 或 GitHub Issue）：
  * Auth 失敗、`JList` 失敗或回傳空清單（可能是 API 異常）。
  * 05:50 時仍有未完成的 JID。
  * 連續 2 晚未成功執行。
* 每月比對：月包發布後，比對該月 `JList` 累計 JID 與月包 JID 數量，差異過大時發通知。

---

## 七、待確認事項與實測紀錄

1. **規模（已取得基準實測）**：
   * 2026-12-14 01:33 CST（GCP `lexcite-jdoc-check-prd7w`）實測：`JList` 回傳 `date: "2026-12-7"`（**月／日不補零**，實作解析須支援 `YYYY-M-D`），單日共 **`3,042` 筆**（前五大：`TPHM` 439、`TNDV` 257、`SLDV` 205、`TNDM` 193、`TCEV` 153）。
   * 抽樣 5 筆 `JDoc` 回應時間：`[1522.2, 1569.5, 1150.0, 1438.7, 1438.5] ms`，**平均 `1,423.8 ms`（約 `1.42 秒`）**。
   * 推估：單執行緒＋`0.5 秒` 間隔（約 `1.92 秒/筆`）時，`3,042` 筆約需 **1 小時 37 分**；若週間高峰達 `8,000～10,000` 筆則約 **4.3～5.3 小時**（接近 05:50 上限，須保留續傳或適度縮短間隔至 `0.1～0.2 秒`）。仍待項目 17 正式試跑 3 晚確認週間變動量。
2. **`JList` 是否可能回傳多日**：規格的輸出格式是陣列，但說明只提到單日；實作需能處理多個 `{date, list}`。
3. **`Delete-Infor` 的格式**：需下載一份確認欄位。
4. **既有網站案件的移除檢查（已完成首次實測）**：2026-12-14 00:50 CST（`lexcite-jdoc-check-64v8l`）對站內 7 件主案＋34 筆引用共 41 筆跑完 `JDoc` 檢查：7 件主案 7/7 公開、29 筆引用公開、3 筆為 1996 年前舊判例、2 筆為家事代碼；套用過濾後已於 01:21 CST（Run `49139651379`）綠燈通過。
