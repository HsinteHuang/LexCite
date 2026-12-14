# LexCite 司法資料儲存與計量分析架構規劃（DuckDB + Parquet / BigQuery / DB 比較）

本文件整理針對 **台灣司法院 OpenData 歷年裁判書（1996～2026，實測 369 個月包、總容量 `52.43 GB`）** 進行儲存、檢索與司法計量分析（Empirical Legal Analysis）的技術評估與架構設計。

---

## 一、原始資料規模與欄位結構

### 1. 實測資料量級（1996/01 ～ 2026/09）
* **壓縮月包 `.rar` 總數與容量**：`369` 檔、**`52.43 GB`**（本機 `--verify-dir` 100% 驗證結果）。
* **解壓後未壓縮 JSON 推估**：約 **315 GB**（單月約 8～15 萬筆，30 年累計約 2,000～2,500 萬筆）。
* **未來自然成長**：每月約 `+0.27～0.30 GB`（每年約 `+3.3～3.5 GB`）。

### 2. 司法院 OpenData 月包 `.rar` 原始 JSON 欄位（共 8 欄）

| # | 欄位名稱 | 型別 | 意義與範例 |
| ---: | :--- | :--- | :--- |
| 1 | `JID` | 字串 | 6 段逗號分隔唯一識別碼（`法院+案類,年度,字別,案號,日期,序號`），例：`TPSV,115,台上,1001,20260902,1` |
| 2 | `JYEAR` | 字串 | 民國年度，例：`115` |
| 3 | `JCASE` | 字串 | 字別，例：`台上`、`重上`、`訴` |
| 4 | `JNO` | 字串 | 案號數字，例：`1001` |
| 5 | `JDATE` | 字串 | 西元 8 碼裁判日期（`YYYYMMDD`），例：`20260902` |
| 6 | `JTITLE` | 字串 | 案由，例：`請求損害賠償`、`過失致死` |
| 7 | `JFULL` | 字串 | 裁判書完整純文字全文（以 `\r\n` 換行，佔總體積 95% 以上） |
| 8 | `JPDF` | 字串 | 司法院線上 PDF 網址（無電子檔時為空字串；`.rar` 內**不含** PDF 實體檔） |

*(註：司法院夜間單筆 `/JDoc` API 回傳格式略有差異，全文與 PDF 會包在 `JFULLX` 物件內：`JFULLTYPE`、`JFULLCONTENT`、`JFULLPDF`。)*

### 3. 計量分析欄位來源拆解
* **可直接由 `JID` 前 4 碼拆出**：法院代碼（前 3 碼，如 `TPS`=最高法院）與案件類別（第 4 碼：`V`=民事、`M`=刑事、`A`=行政、`P`=懲戒、`C`=憲法）。
* **埋在 `JFULL` 全文內、轉檔時需程式抽取**：主文結果（上訴駁回／廢棄／刑度／判賠金額）、引用他案判決字號清單、引用法條清單、法官／合議庭成員、當事人／代理人、字數等。

---

## 二、為什麼不能把 `.rar` 直接全部放入試算表（Google Sheets / Excel）？

1. **單一儲存格字數上限**：Google Sheets 上限 **50,000 字元**、Excel 上限 **32,767 字元**；複雜民刑事判決全文（`JFULL`）動輒超過 5～20 萬字，匯入會直接報錯或截斷。
2. **總列數／儲存格數上限**：Google Sheets 整份上限 **1,000 萬格**、Excel 單工作表上限 **1,048,576 列**，完全無法容納數千萬筆歷年判決。
3. **無索引與效能瓶頸**：試算表無法做主鍵與全文索引，且超過數萬筆長文時瀏覽器與 GAS 皆會卡死或逾時。
* **正確用法**：試算表只適合放 **精選管理總表（不含全文）**，或是放 **經由 DuckDB / BigQuery 計算篩選後的最終統計報表（CSV/XLSX）**。

---

## 三、各式儲存與分析方案完整比較

| 方案 | 每月額外費用 | 能否放全 30 年全文 | 計量分析能力 | 適合場景與限制 |
| :--- | :--- | :--- | :--- | :--- |
| **Google Drive `.rar` + `jid_index/`**<br>*(LexCite 現行)* | **NT\$0** | ✅（母檔 52.43 GB ＋索引 ~0.15 GB） | ❌ 無法跨年統計內容 | **最省錢、零維護**；適合依 `JID` 反查連結、每 2 小時自動解析單案圖譜 |
| **DuckDB + Parquet**<br>*(本機分析首選)* | **NT\$0** | ✅（ZSTD 壓縮約 60～75 GB） | ✅ **極強**（欄式高速多核掃描，比傳統 DB 快 10～50 倍） | 免架伺服器、直接 SQL 查檔案；**可與 GitHub Actions 共用 Google Drive 上的輕量 Parquet** |
| **GCP BigQuery**<br>*(雲端分析首選)* | 純結構化表 **NT\$0**；<br>含全文約 **NT\$45/月** *(90 天後 Physical 計費)* | ✅（Physical 壓縮約 78.6 GiB） | ✅ **極強**（原生接 Looker Studio / Google Sheets） | 每月免費 10 GiB 儲存 + 1 TiB 查詢；**務必設按月分區＋每日查詢配額上限防爆表** |
| **MSSQL Express** | **NT\$0** | ❌ 單 DB 上限 **10 GB**（2022 及以前）或 **50 GB**（2025） | ⚠️ 受限 **1.4 GB RAM / 4 核**，大表統計較慢 | SQL Server 2025 Express 僅夠放「不含全文的結構化表」；若熟 MSSQL 建議改裝免費 **Developer Edition**（無上限，限個人研究開發） |
| **PostgreSQL** | **NT\$0**（開源可商用） | ✅（視本機硬碟） | 中等（列式儲存，硬碟佔用約 Parquet 的 3～5 倍） | 適合**常駐網站後端、多人高併發讀寫、單筆精準查找與頻繁修改** |

### 補充：GCP BigQuery 精準月費試算（依實測 `52.43 GB` 全庫）
* 採 **Physical 實體壓縮計費**（Time Travel 調為 2 天、歷史月份不修改以享 90 天後半價長期儲存）：
  * 推估實體壓縮容量：約 `78.6 GiB`（扣每月 10 GiB 免費額度 → 計費 `68.6 GiB`）。
  * **前 90 天活躍儲存**：約 `$2.75 / 月`（約 **NT\$89 / 月**）。
  * **90 天後長期儲存**：約 `$1.37 / 月`（約 **NT\$45 / 月**，一年約 NT\$540）。
* **查詢費避雷**：無論儲存採 Logical 或 Physical，查詢掃描一律以未壓縮 Logical 容量（~315 GiB）計費，切勿對全庫 `JFULL` 反覆執行 `LIKE` 全掃；建議拆成「不含全文的結構化計量表（~5～10 GiB，**月費幾乎 NT\$0**）」與「原始全文表」，並在 GCP Console 設定每日查詢掃描上限（例如 `30 GB / 天`）。

---

## 四、什麼是 DuckDB + Parquet？

* **Parquet（`.parquet`）**：一種**縱向欄式儲存＋高倍壓縮**的開放資料檔案格式。
  * 與 `.rar`（必須拆箱解壓才能讀）和 `.json`/`.csv`（橫向儲存，查一欄得掃整列全文）不同，Parquet 允許**不解壓直接只讀取 SQL 指定的欄位**（例如只讀 `court`、`jyear`，完全跳過幾十 GB 的 `jfull`）。
  * 為業界共通標準，Python（pandas / polars）、R、Power BI 與 **GCP BigQuery** 皆原生相容。
* **DuckDB**：一套**免架伺服器、開源免費**的嵌入式 SQL 分析引擎（可理解為「本機版的 BigQuery」）。
  * 在 Python 只需 `pip install duckdb`，不用建主機服務、不用先匯入資料庫，即可直接用標準 SQL 查詢整個資料夾的 `.parquet` 檔並匯出 CSV / Excel。

---

## 五、「本機 ↔ GitHub」分流同步架構（DuckDB + Parquet + Google Drive）

由於 GitHub Repo 單檔硬上限 **100 MB**（整體建議 < 1～5 GB），大檔案不可提交進 Git，但可透過 **「程式走 GitHub、資料走 Google Drive」** 達成兩端完全同步且零月費：

```text
【分析程式碼、SQL 查詢腳本、最終統計圖表 JSON（幾十 KB）】
    └── 存 GitHub Repo ──▶ 本機 ↔ GitHub 用 git pull / push 同步

【結構化計量資料 parquet_metrics/*.parquet（不含全文，30 年約 2~4 GB）】
    └── 存 Google Drive ──▶ 本機（電腦版同步）↔ GitHub Actions（用 GDRIVE_OAUTH_JSON 讀取）

【含完整全文資料 parquet_full/*.parquet（含 JFULL，30 年約 60~75 GB）】
    └── 存本機硬碟 / Google Drive ──▶ 本機 DuckDB 隨時全庫查全文（0 費用、不限次數）
                                    GitHub Actions 若需讀全文則按年/月單檔載入（受限 Runner ~14 GB 暫存碟）
```

---

## 六、關聯式資料模型（Star Schema）與 OLTP / OLAP 分工原則

### 1. 是否需要「關聯式」設計？
需區分 **「關聯式資料模型（拆多張表＋`JOIN`）」** 與 **「傳統關聯資料庫伺服器（MSSQL / PostgreSQL 常駐主機）」** 兩件事：
* **關聯式多表設計**：**需要且推薦**。DuckDB 與 BigQuery 皆為完整標準 SQL 關聯引擎，直接將多張關聯表存成 `.parquet` 即可執行高速 `JOIN`。
* **傳統 RDBMS 伺服器（OLTP）**：依操作型態分工：
  * **歷年判決計量分析（OLAP）**：每月整批新增、歷史幾乎不改、以跨年統計／網路分析為主 → **DuckDB + Parquet / BigQuery** 較傳統資料庫快 10 倍以上、硬碟省 3～5 倍且免顧主機。
  * **未來多人互動系統（OLTP）**：若 LexCite 擴充多使用者帳號、即時線上標註、筆記協作與付費權限等高頻單筆讀寫（ACID）需求 → 另開輕量 **PostgreSQL**（如 Supabase / Neon）管理系統互動小資料，與 30 年判決母體（Parquet / BigQuery）形成現代標準 **OLTP + OLAP 混用架構**。

### 2. 建議的 4 張 Parquet 關聯表（星狀結構，依版本與月包月份分區＋ZSTD 壓縮）

為兼顧 **GCP Cloud Run 記憶體上限**、**司法院舊月份重打包（`Update`）覆蓋效率** 與 **抽取規則演進的可重現性**，原始全文表採「`pkg_year=<YYYY>/pkg_month=<YYYYMM>`」分區；而由 `JFULL` 程式抽取的三張衍生表則額外以 **`extractor_version=<ver>`** 分版存放，確保新舊規則互不覆蓋、可並存比對：

```text
[1] judgments/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet          （判決主表：1 案 1 列，PK = jid）
      ├── [2] citation_edges/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet   （引用關係表：1 條引用邊 1 列，FK = source_jid → target_jid）
      ├── [3] statute_mentions/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet （法條引用表：1 筆法條引用 1 列，FK = jid）
      └── [4] judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet                       （原始全文表：無損母檔，不依抽取版本分版）
```

> [!WARNING]
> **分區鍵語意提醒（避免誤用）**：
> * `pkg_year=` 與 `pkg_month=` 代表的是**司法院月包的發布月份**（例如 `pkg_year=2025/pkg_month=202501`），**不是**判決本身的裁判日期 `jdate`（早年月包或 `Update` 重打包皆可能收錄跨年份判決）。
> * 因此，查詢時若用 `WHERE jdate BETWEEN ...`，**Hive 目錄分區剪枝不會生效**（需靠各 Parquet 內的 `jdate` Min/Max 統計跳過 Row Group）；唯有以 `WHERE extractor_version = ...`、`WHERE pkg_year = ...` 或 `WHERE pkg_month = ...` 篩選時，才會觸發目錄層級的分區剪枝。

> [!TIP]
> **切檔與轉檔工程設計原則**：
> 1. **依月包切檔與全域掃描規則**：司法院重打包某個月（如 `202501_Update1.rar`）時，只需重轉並覆蓋單一 `pkg_year=2025/pkg_month=202501/data.parquet`（約 150～200 MB），不必重讀整年 2～3 GB。查詢時全文表可直接以 `**/*.parquet` 跨月掃描；**三張衍生表因含多版本目錄，查詢時須先以 `WHERE extractor_version = ...` 指定版本**，再以 `**/*.parquet` 跨月掃描。
> 2. **兩段式轉檔＋規則版本隔離**：先將 `.rar` 原始 8 欄（另附 `source_pkg`、`ingested_at`）無損轉寫為 `judgments_fulltext`（**Step 1**），再由 `judgments_fulltext` 抽取出其餘 3 張結構化分析表（**Step 2**）。日後改良主文／法條／引用抽取規則時，只需遞增 `extractor_version`（例如 `v1.0.0` → `v2.0.0`）重算 Step 2，舊版結果完整保留供差異比對與論文重現，永遠不需再重拆 369 個 `.rar`。
> 3. **單一來源分區鍵（不重複寫入檔案）**：`extractor_version`、`pkg_year`、`pkg_month` 三個分區鍵**只存於 Hive 分區路徑**，寫入 `.parquet` 檔時不重複寫入檔案欄位，讀取時統一由 `read_parquet(..., hive_partitioning=true)` 自動帶出，避免欄位名稱衝突或型別不一致。
> 4. **`Update` 重打包的衍生表重算規則**：當月包發生 `Update` 覆蓋全文表時，**已發布（論文已引用）的舊 `extractor_version` 凍結不重算**（確保既有數據可重現），**僅重算目前使用中的 `extractor_version`**，並於 `synced_rar_manifest.json`（或轉檔紀錄 log）記下該次重算的 `pkg_month`、`source_pkg` 與 `extractor_version`。

#### 表 1：`judgments/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`（判決主表，不含 `JFULL`）

| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `jid` | `VARCHAR` | 原始 6 段官方 `JID`（主鍵 PK，單月包內依 `jid` 去重；跨月全域查詢需經 `judgments_latest` 取最新版） |
| `source_pkg` | `VARCHAR` | 來源月包識別（如 `199601`、`199605_Update20240315`；每日增量為來源檔名 `jlist-YYYYMMDD-<run_id>-pNN`） |
| `change_date` | `DATE` | **版本日期**：月包檔名中的 Update 日期（純月包取該月最後一天）、每日增量為 `JList` 日期。**不是裁判日期** |
| `ingested_at` | `TIMESTAMP` | 轉檔寫入時間（UTC）；同一 `jid` 依 `change_date DESC, ingested_at DESC` 取最新版 |
| `case_key` | `VARCHAR` | 案號鍵（法院代碼＋案類字母，如 `TPSV-112-台上-1663`），供 `citation_edges.target_case_key` 直接 `JOIN` |
| `extractor_version` | `VARCHAR` *(Hive 分區)* | 抽取規則版本號（如 `v1.0.0`；**由分區目錄提供，不存於檔案內**，讀取時由 `hive_partitioning=true` 帶出） |
| `court_code` | `VARCHAR` | 法院前 3 碼（如 `TPS`、`TPH`、`TPD`） |
| `court_name` | `VARCHAR` | 法院中文名稱（如 `最高法院`） |
| `case_type` | `VARCHAR` | 案類（`民事` / `刑事` / `行政` / `懲戒` / `憲法`） |
| `jyear` | `INTEGER` | 民國年度（如 `115`） |
| `jcase` | `VARCHAR` | 字別（如 `台上`、`重上`、`訴`） |
| `jno` | `INTEGER` | 案號數字 |
| `jdate` | `DATE` | 裁判日期（西元日期型別，方便時間序列統計） |
| `jtitle` | `VARCHAR` | 案由 |
| `has_pdf` | `BOOLEAN` | 是否有司法院電子 PDF（`JPDF != ""`） |
| `text_len` | `INTEGER` | 判決書全文字元數 |
| `disposition_snippet` | `VARCHAR` | 截取之主文摘要（供勝敗訴／維持廢棄／量刑分類） |

#### 表 2：`citation_edges/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`（引用關係表）

| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `source_jid` | `VARCHAR` | 本案 `JID`（外鍵 FK → `judgments.jid`） |
| `source_pkg` | `VARCHAR` | 來源月包識別（搭配 `source_jid` 對應 `judgments_latest` 最新版本，避免重複計算） |
| `extractor_version` | `VARCHAR` *(Hive 分區)* | 抽取規則版本號（如 `v1.0.0`；**由分區目錄提供，不存於檔案內**） |
| `target_case_key` | `VARCHAR` | 被引用案號標準鍵，**含案類字母**（如 `TPSV-112-台上-1663`、`TPSM-112-台上-1663`：最高法院民刑事可能同字號，不可合併） |
| `target_type_inferred` | `BOOLEAN` | 案類字母是否為推定（引文未載明「民事／刑事／行政」時，沿用引用方案類） |
| `target_jid` | `VARCHAR` | 經 `jid_index` 反查定位之完整 6 段 `JID`（可為 NULL） |
| `stance` | `VARCHAR` | 引用立場（`aligned` / `partial` / `indirect_lower` 等，供進階計量） |
| `occurrence_count` | `INTEGER` | 同一判決內引述次數 |

#### 表 3：`statute_mentions/extractor_version=<ver>/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`（法條引用表）

| 欄位名稱 | 型別 | 說明 |
| :--- | :--- | :--- |
| `jid` | `VARCHAR` | 本案 `JID`（外鍵 FK → `judgments.jid`） |
| `source_pkg` | `VARCHAR` | 來源月包識別（搭配 `jid` 對應 `judgments_latest` 最新版本，避免重複計算） |
| `extractor_version` | `VARCHAR` *(Hive 分區)* | 抽取規則版本號（如 `v1.0.0`；**由分區目錄提供，不存於檔案內**） |
| `law_name` | `VARCHAR` | 法規名稱（如 `民法`、`刑法`、`民事訴訟法`） |
| `article_no` | `VARCHAR` | 條文編號原文（如 `第184條之1第1項第2款`） |
| `article` | `INTEGER` | 條號（如 `184`），依條文分組統計用 |
| `article_sub` | `INTEGER` | 「之」幾（如 `1`；無則 NULL） |
| `paragraph` | `INTEGER` | 項（無則 NULL） |
| `subparagraph` | `INTEGER` | 款（無則 NULL） |

#### 表 4：`judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`（全文表，垂直分割）
* **欄位**：`jid`（PK）、`source_pkg`、`change_date`（版本日期，同表 1）、`ingested_at`、`jfull`（完整全文）、`jpdf`（PDF 網址），以及原始欄位 `raw_jyear`、`raw_jcase`、`raw_jno`、`raw_jdate`、`raw_jtitle`（無損保留原始 8 欄）。
* **已移除判決不寫入**：轉檔時排除 `tombstones.jsonl`（第 16 項刪除流程產生）與 `--exclude-jids-file` 所列 `jid`；`--verify` 檢查殘留為 0。
* **單筆取版規則**：當 `process_gdrive_queue.py` 依 `jid` 跨月包或跨重打包查詢全文時，比照 `judgments_latest` 以 **`ORDER BY change_date DESC, ingested_at DESC LIMIT 1`** 取得最新版本；Step 2 抽取衍生表時亦直接沿用該列之 `source_pkg` 與 `ingested_at`。
* **寫入最佳化**：轉檔寫出時先 **`ORDER BY jid`**，並設定 **`COMPRESSION ZSTD`** 與較小的 **`ROW_GROUP_SIZE 10000`**（預設 122,880 列對長文過大）。如此 `process_gdrive_queue.py` 查單筆 `JID` 時可透過 Row Group Min/Max 剪枝，僅需讀取約 20～30 MB 壓縮區塊（單月檔約 1/10；解壓至記憶體約 120～150 MB）即可取得全文。
* 平常跑計量分析完全不碰此表；僅在需要全文檢索、單案建圖或送 **Gemini API** 抽取新變數時依 `jid` 精準讀取，可無損取代 `.rar` 作為免解壓母檔。

#### 分析層：`analysis/extractor_version=<ver>/*_latest.parquet`（預先去重）

`build_parquet.py --materialize-latest` 在轉檔後產生三個已去重的檔案，**日常分析直接讀這三個檔，不必每次對 2,500 萬列執行視窗函數**：

| 檔案 | 內容 | 排序（加速常見篩選） |
| :--- | :--- | :--- |
| `judgments_latest.parquet` | 每個 `jid` 只留最新版 | `court_code, jdate` |
| `citation_edges_latest.parquet` | 只保留最新版判決的引用邊 | `target_case_key` |
| `statute_mentions_latest.parquet` | 只保留最新版判決的法條 | `law_name, article` |

```sql
-- 例：民法第 184 條被引用件數的年度趨勢（只讀結構化小檔，不碰全文）
SELECT year(j.jdate) AS y, COUNT(DISTINCT s.jid) AS cases
FROM 'analysis/extractor_version=v1.0.0/statute_mentions_latest.parquet' s
JOIN 'analysis/extractor_version=v1.0.0/judgments_latest.parquet' j USING (jid)
WHERE s.law_name = '民法' AND s.article = 184
GROUP BY y ORDER BY y;

-- 例：被引用最多的最高法院民事判決（引用鍵與主表 case_key 直接 JOIN）
SELECT e.target_case_key, COUNT(DISTINCT e.source_jid) AS cited_by, t.jtitle
FROM 'analysis/extractor_version=v1.0.0/citation_edges_latest.parquet' e
LEFT JOIN 'analysis/extractor_version=v1.0.0/judgments_latest.parquet' t ON t.case_key = e.target_case_key
WHERE e.target_case_key LIKE 'TPSV-%'
GROUP BY ALL ORDER BY cited_by DESC LIMIT 20;
```

#### 月包檔名規則（`build_parquet.py`）

| 檔名 | 範例 | `source_pkg` | `change_date` |
| :--- | :--- | :--- | :--- |
| 純月包 | `199601.rar` | `199601` | 該月最後一天 |
| 官方重打包 | `199605--(20240315Update).rar` | `199605_Update20240315` | `2024-03-15` |
| 舊式編號 | `202501_Update1.rar` | `202501_Update1` | 該月最後一天 |

同月多檔取最新者；**有無法辨識的檔名時拒絕執行**（避免靜默漏月）。

---

## 七、DuckDB 本機分析範例（Python）

> [!IMPORTANT]
> **跨月去重與版本鎖定原則**：同一筆 `JID` 可能出現在不同月份的月包（跨月重送／補正），或在 `Update` 流程未覆蓋舊檔時並存；且衍生表會隨規則演進並存多個 `extractor_version`。進行全域計量統計時，**一律先指定目標 `extractor_version` 並透過 `judgments_latest` View 查詢**（依 `change_date DESC, ingested_at DESC` 取最新版），`citation_edges` 與 `statute_mentions` 亦須以 `jid + source_pkg + extractor_version` 對應，避免重複計算或混入不同規則版本。

```python
import os
import duckdb

PARQUET_DIR = os.environ.get("PARQUET_DIR", "D:/LexCite/parquet").replace("\\", "/")
EXTRACTOR_VER = "v1.0.0"  # 鎖定論文／分析使用的抽取規則版本
con = duckdb.connect()

# 0. 建立全域去重 View（鎖定 extractor_version，並依 jid 取最新月包／最新入庫版本）
con.execute(f"""
    CREATE OR REPLACE VIEW judgments_latest AS
    SELECT *
    FROM read_parquet('{PARQUET_DIR}/judgments/**/*.parquet', hive_partitioning=true)
    WHERE extractor_version = '{EXTRACTOR_VER}'
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY jid
        ORDER BY change_date DESC, ingested_at DESC
    ) = 1
""")

# 範例 1：跨 30 年案由與法院件數統計（查 judgments_latest，不重複計算）
df = con.execute("""
    SELECT
        court_name,
        jyear,
        COUNT(*) AS case_count,
        AVG(text_len) AS avg_chars
    FROM judgments_latest
    WHERE jtitle LIKE '%損害賠償%'
    GROUP BY court_name, jyear
    ORDER BY jyear DESC, case_count DESC
""").df()
df.to_csv("damage_stats.csv", index=False, encoding="utf-8-sig")

# 範例 2：關聯 JOIN 計算「全台灣被引用最多次的前 20 名判決」（以 jid + source_pkg + extractor_version 對應）
top_cited = con.execute(f"""
    SELECT
        e.target_case_key,
        COUNT(DISTINCT e.source_jid) AS cited_by_cases,
        MIN(j.jdate) AS first_cited_date,
        MAX(j.jdate) AS last_cited_date
    FROM read_parquet('{PARQUET_DIR}/citation_edges/**/*.parquet', hive_partitioning=true) e
    JOIN judgments_latest j
      ON e.source_jid = j.jid
     AND e.source_pkg = j.source_pkg
     AND e.extractor_version = j.extractor_version
    GROUP BY e.target_case_key
    ORDER BY cited_by_cases DESC
    LIMIT 20
""").df()
print(top_cited)

# 範例 3：轉檔完成後驗證跨月重複規模（必跑檢查；鎖定單一 extractor_version）
dup_check = con.execute(f"""
    SELECT
        COUNT(*) AS dup_jids,
        COALESCE(SUM(n) - COUNT(*), 0) AS extra_rows
    FROM (
        SELECT jid, COUNT(*) AS n
        FROM read_parquet('{PARQUET_DIR}/judgments/**/*.parquet', hive_partitioning=true)
        WHERE extractor_version = '{EXTRACTOR_VER}'
        GROUP BY jid
        HAVING n > 1
    )
""").df()
print(dup_check)
```

* **判讀方式**（本檢查針對單一 `extractor_version` 內的跨月包重複，不會把不同版本誤判為重複）：
  * `dup_jids = 0`：目前該版本全庫無跨月重複；`judgments_latest` 仍建議保留以防日後 `Update` 出錯。
  * `dup_jids > 0`：可抽查重複 `jid` 比對各版 `JFULL` 差異（確認屬內容補正或單純重送），並於實證研究方法論中交代此去重規則。

---

## 八、DuckDB + Parquet 上線執行順序與 5 TB 冷備份策略

由於 Google Drive 具備 **5 TB 空間**，全套 `.rar`（`52.43 GB`）與全套 Parquet（約 `60～75 GB`）合計僅約 `120 GB`（佔總配額不到 3%），因此**不需急於刪除 `.rar`**，可直接採用「**本機轉歷史全庫 ＋ Google Drive 雙軌冷備份 ＋ GCP 增量更新**」架構：

### 1. 若未來要退場 `.rar` 前的 3 個必備前提
1. **必須完整保留 `JFULL` 全文（無損轉存）**：只有把原始 8 欄（含完整 `JFULL` 與 `JPDF`，另附 `source_pkg` 與 `ingested_at` 兩個追溯欄位）無損寫入 `judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`，並核對總筆數與 `.rar` 100% 相等，才可取代 `.rar`；若只轉出不含全文的計量表，**嚴禁刪除 `.rar`**。
2. **既有自動化腳本先完成切換**：`scripts/process_gdrive_queue.py` 需先從「下載 `.rar` + `unar` 解壓」改為「由 DuckDB 讀取單月 Parquet 擷取單筆 JSON」；`scripts/opendata_sync.py` 需改用 `synced_rar_manifest.json` 追蹤已同步月份，達成「抓新 `.rar` → 轉寫單月 Parquet → 刪除暫存 `.rar`」。
3. **保留司法院重打包（`Update`）追蹤與版本凍結規則**：在 `synced_rar_manifest.json` 記錄各月份最新已入庫的 `(filename, size_bytes)`；GCP 每月全庫 `HEAD` 掃描偵測到新 `Update` 檔或大小變更時，先覆蓋該單月全文表 `judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`，**已發布（論文已引用）的舊 `extractor_version` 凍結不重算，僅重算目前使用中的 `extractor_version`**，並於 `synced_rar_manifest.json`（或轉檔 log）記錄重算月份與版本。

### 2. 建議三階段上線順序

| 階段 | 執行內容 | 驗收指標 |
| :--- | :--- | :--- |
| **階段一：本機全庫轉檔與驗證** | 1. 保留 Google Drive 既有 369 檔 `.rar`（`52.43 GB`）不動作為冷備份。<br>2. 於**本機電腦**執行斷點續傳轉檔腳本，先產出 `judgments_fulltext/pkg_year=<YYYY>/pkg_month=<YYYYMM>/data.parquet`（Step 1），再衍生 3 張帶 `extractor_version` 的計量分析表（Step 2）。<br>3. 轉檔驗證完成後，**移至具備 1 Gbps 等級大頻寬上傳環境的地點**批量上傳整套 Parquet（約 `60～75 GB`）至 Google Drive，避免家用小頻寬長期佔線。 | 核對各月份與全庫總筆數 100% 一致，並抽樣驗證 `JFULL` 全文、跨月去重（`dup_jids`）、單筆讀取延遲與引用抽取結果無誤。 |
| **階段二：管線切換期** | 1. 改寫 `scripts/process_gdrive_queue.py` 改由 DuckDB 讀單月 Parquet 取單筆判決。<br>2. 更新 GCP `lexcite-opendata-sync` 流程為「每月全庫 `HEAD` 比對 `manifest.json` → 僅下載缺漏或 `Update` 月包 → 轉寫單月 Parquet 與更新 `jid_index` → 刪暫存 `.rar`」。 | 以 GitHub Actions 與 Cloud Run 實際跑通新案件建圖與月包增量／`Update` 覆蓋流程，確認無錯誤。 |
| **階段三：雙軌維運／選擇性清理** | 確認階段一與階段二連續穩定運作後，可視需求決定是否保留 Google Drive 既有 369 檔 `.rar` 作為歷史冷備份（5 TB 空間下可安心保留，不強制刪除）。 | Google Drive 具備無損 Parquet（約 60～75 GB）與輕量 `jid_index/`（~0.15 GB），兼具網站極速取檔與跨 30 年計量分析能力。 |

### 3. 本機目錄環境變數約定（Windows / `scripts/.env.sync`）

本機轉檔與同步腳本統一透過以下環境變數讀取目錄路徑（大寫蛇形命名，與 `scripts/opendata_sync.py` 沿用慣例一致）：

| 環境變數 | 用途說明 | 建議設定範例 |
| :--- | :--- | :--- |
| **`DOWNLOAD_DIR`**<br>*(或 **`RAR_DIR`**)* | 原始司法院 `.rar` 月包本機目錄（`opendata_sync.py` 既有變數；轉檔腳本優先讀 `RAR_DIR`，未設則 fallback 讀 `DOWNLOAD_DIR`） | `D:\LexCite\rar`（或 Google Drive 掛載路徑） |
| **`PARQUET_DIR`** | DuckDB / Parquet 輸出與查詢目錄（內含 `judgments/`、`citation_edges/`、`statute_mentions/`、`judgments_fulltext/` 與 `synced_rar_manifest.json`） | `D:\LexCite\parquet`（建議放本機高速硬碟／SSD） |

## 法院代碼表（`analysis/court_codes.parquet`／`.csv`）

司法院未公開法院代碼對照表，故由判決書首行的法院自稱統計產生（`build_court_codes()`，於 `--materialize-latest` 時重建）。證據不足時名稱留空，不依代碼字母推測。

| 欄位 | 說明 |
| :--- | :--- |
| `court_code` | JID 前三碼 |
| `court_name` | 採用名稱：程式內對照表優先，否則用統計產生的名稱 |
| `static_name`／`derived_name` | 程式內對照表名稱／統計產生的名稱 |
| `header_court`、`court_evidence`、`court_purity` | 首行最常見的法院名稱、筆數、在有寫法院的判決中所占比例 |
| `header_branch`、`branch_evidence`、`branch_purity` | 首行最常見的簡易庭／地方行政訴訟庭名稱與證據 |
| `n_judgments` | 該代碼的判決總數 |
| `status` | `static_confirmed`、`static_conflict`、`static_only`、`derived`、`derived_court_only`、`insufficient_evidence` |

```sql
-- 名稱不足或有衝突的代碼
SELECT * FROM 'analysis/court_codes.parquet' WHERE status IN ('static_conflict', 'insufficient_evidence');
```

## 每日同步資料（第 17-2 項，`--step daily`，`--step all` 時最後執行）

`daily_sync.py` 每晚寫入 Drive `LexCite/sync/daily/jlist-<JList 日期>-<run_id>.jsonl.gz`，本機 `build_parquet.py` 依 `change_date` 的年月併入：

| 檔案 | 說明 |
| :--- | :--- |
| `judgments_fulltext/pkg_year=Y/pkg_month=M/daily-<來源檔名>.parquet` | 與月包 `data.parquet` 並存，**不覆蓋**月包 |
| `judgments`／`citation_edges`／`statute_mentions` 下同名 `daily-*.parquet` | 衍生表 |

* `source_pkg` 為來源檔名（如 `jlist-20261208-20261215-000349-d7e2d6`），`change_date` 為 JList 日期，`ingested_at` 為抓取時間（UTC）。
* `judgments_latest` 依 `change_date DESC, ingested_at DESC` 取最新版，所以同一判決的每日版本與月包版本會自動取較新者；`--verify` 的 `dup_jids` 因此會計入「同時有月包版與每日版」的判決，屬正常。
* 撤除清單：`sync/tombstones/*.jsonl` 每次執行都會讀入。清單變更時，只有**確實含有被撤除判決**的月份或每日檔才會重寫並重建衍生表，其他只更新紀錄。
* manifest 的 `daily` 區段記錄每個來源檔的筆數、月份與衍生表版本；`--verify` 比對每日檔總筆數並檢查衍生表是否齊全。

