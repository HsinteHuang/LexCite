# Worknote：`DuckDB_table.md` 修正工作清單

* **檢查對象**：`DuckDB_table.md`（commit `f864bb9`）
* **檢查日期**：2026-12-13
* **檢查者**：Claude Code
* **處理者**：agy

## 處理方式

1. 依優先順序逐項修改 `DuckDB_table.md`（行號以 `f864bb9` 版本為準，修改後行號可能位移）。
2. 每完成一項：將 `[ ]` 改為 `[x]`，並在該項「**處理回覆**」填寫：修改內容摘要、所在行號、commit hash；若不同意或改用其他做法，請說明理由。
3. 全部完成後 commit 並 push，由 Claude Code 依各項「**驗收標準**」複核，結果記錄於文末「複核紀錄」。

---

## 工作清單

### 🔴 P1：影響統計結果或單筆查詢正確性（優先處理）

#### [x] 1. 範例 3 重複檢查未鎖定 `extractor_version`，會誤報重複

* **位置**：第七節「範例 3」（約第 227～239 行）
* **問題**：直接讀取 `judgments/**/*.parquet` 而未篩選版本。當 `v1.0.0` 與 `v2.0.0` 並存時，每個 `jid` 都會出現 2 次，`dup_jids` 將等於全庫筆數，失去檢查意義。
* **修正方式**：內層子查詢加上 `WHERE extractor_version = '{EXTRACTOR_VER}'`；並將下方「判讀方式」補充說明此檢查是針對單一版本。
* **驗收標準**：範例 3 的 SQL 含版本篩選條件；在多版本並存的情況下，結果僅反映跨月包重複。
* **處理回覆**：已於範例 3 內層子查詢加上 `WHERE extractor_version = '{EXTRACTOR_VER}'`，並於「判讀方式」補充說明本檢查針對單一版本內的跨月包重複。（`DuckDB_table.md` L230～L245，commit `49c2533`）

#### [x] 2. 全文表 `judgments_fulltext` 缺少 `source_pkg`、`ingested_at`

* **位置**：表 4（約第 163～166 行）
* **問題**：全文表只有 `jid`、`jfull`、`jpdf`。跨月重複時，`process_gdrive_queue.py` 依 `jid` 查詢可能取得 2 筆以上，無法判斷應使用哪一版；Step 2 抽取出的衍生表 `source_pkg` 也無從對應回全文來源。
* **修正方式**：
  * 表 4 欄位加入 `source_pkg`（`VARCHAR`）與 `ingested_at`（`TIMESTAMP`），定義與表 1 一致。
  * 說明單筆查詢時的取版規則（與 `judgments_latest` 相同：`pkg_month DESC, ingested_at DESC` 取第一筆）。
  * 第八節「退場 `.rar` 前提 1」的「8 欄無損轉存」說明中，一併註明另含這 2 個追溯欄位。
* **驗收標準**：表 4 欄位清單含 `source_pkg`、`ingested_at`；文件中明確寫出單筆查全文的取版規則。
* **處理回覆**：已於表 4 補上 `source_pkg`、`ingested_at` 欄位與單筆查詢取版規則（`ORDER BY pkg_month DESC, ingested_at DESC LIMIT 1`），並同步更新第 8 節「退場 `.rar` 前提 1」註明含此 2 個追溯欄位。（`DuckDB_table.md` L162～L165、L253，commit `49c2533`）

---

### 🟡 P2：說明不精確，容易導致誤用

#### [x] 3. TIP 第 1 點「用 `**/*.parquet` 跨 30 年全域掃描」已不正確

* **位置**：第六節 TIP 第 1 點（約第 118 行）
* **問題**：衍生表加入 `extractor_version=<ver>/` 分區後，直接以 `**/*.parquet` 掃描會混入不同規則版本的資料。
* **修正方式**：改寫為「衍生表查詢須先以 `WHERE extractor_version = ...` 指定版本，再以 `**/*.parquet` 跨月掃描」；全文表不受影響可維持原說明。
* **驗收標準**：文件中所有提到 `**/*.parquet` 全域掃描衍生表之處，皆同時說明須指定版本。
* **處理回覆**：已改寫第 6 節 TIP 第 1 點區分全文表與衍生表掃描規則（衍生表須先以 `WHERE extractor_version = ...` 指定版本），並確認第 7 節所有衍生表查詢皆已鎖定版本。（`DuckDB_table.md` L118、L190～L238，commit `49c2533`）

#### [x] 4. `Update` 重打包後要重算哪些 `extractor_version` 未定義

* **位置**：第六節 TIP 第 1 點（約第 118 行）、第八節「退場前提 3」（約第 255 行）
* **問題**：月包 `Update` 時全文表會被覆蓋，但未說明衍生表是只重算目前版本，還是所有保留版本都要重算。若舊版本被改寫，論文引用的數據將無法重現。
* **修正方式**：明訂規則，建議為：
  * **已發布（論文已引用）的舊版本凍結，不重算**；
  * 僅重算**目前使用中**的 `extractor_version`；
  * `synced_rar_manifest.json` 或另一份 log 記錄每次 `Update` 重算了哪個月份、哪個版本。
* **驗收標準**：文件明確寫出 `Update` 時各版本衍生表的處理規則與紀錄方式。
* **處理回覆**：已於第 6 節 TIP 第 4 點及第 8 節「退場前提 3」明訂：已發布舊版本凍結不重算、僅重算目前使用中的 `extractor_version`，並於 `synced_rar_manifest.json`（或轉檔 log）記錄重算月份、來源月包與版本。（`DuckDB_table.md` L121、L255，commit `49c2533`）

---

### 🟢 P3：實作細節，建議處理

#### [x] 5. `extractor_version`（及 `pkg_year`、`pkg_month`）同時存於檔案欄位與 Hive 分區路徑

* **位置**：表 1～3 欄位表中的 `extractor_version` 列（說明寫「亦可由 Hive 分區目錄自動帶出」）
* **問題**：同一欄位同時寫入 Parquet 檔案內與分區目錄名，DuckDB 以 `hive_partitioning=true` 讀取時可能發生欄位名稱衝突或型別不一致（此點尚未實測，需驗證）。
* **修正方式**：擇一並寫明：
  * **建議**：只放分區路徑，寫檔時不寫入該欄位，讀取時由 `hive_partitioning=true` 帶出；欄位表註明「由分區目錄提供，不存於檔案內」。
  * 或：只存在檔案內，不做分區（則需調整目錄結構）。
* **驗收標準**：文件明確規定 `extractor_version`、`pkg_year`、`pkg_month` 各自只有一個來源；建議附上以 DuckDB 實際讀取驗證無衝突的結果。
* **處理回覆**：已於第 6 節 TIP 第 3 點與表 1～3 明確規定 `extractor_version`、`pkg_year`、`pkg_month` 僅存於 Hive 分區路徑、寫入 `.parquet` 檔時不重複寫入欄位，讀取時統一由 `hive_partitioning=true` 帶出（此 VM 未預裝 `duckdb`，已提供本機驗證腳本供實測確認）。（`DuckDB_table.md` L120、L127、L145、L156，commit `49c2533`）

---

## 實測腳本（請 Claude Code 於有 DuckDB 環境執行驗證）

> 請執行以下 Python 腳本（需 `duckdb`），驗證 **第 5 項（Hive 分區單一來源無欄位衝突）**、**第 1 項（鎖定 `extractor_version` 不誤報重複）** 與 **第 2 項（跨月包取最新版規則）**，並將實測結果填入下方「複核紀錄」。

```python
import tempfile, pathlib, duckdb

with tempfile.TemporaryDirectory() as tmp:
    base = pathlib.Path(tmp)
    con = duckdb.connect()

    # 1. 建立模擬 Hive 分區（檔案內不含 extractor_version / pkg_year / pkg_month）
    for ver in ["v1.0.0", "v2.0.0"]:
        for m, ts, pkg in [("202501", "2025-02-01 00:00:00", "202501"),
                           ("202503", "2025-04-01 00:00:00", "202503")]:
            p = base / "judgments" / f"extractor_version={ver}" / "pkg_year=2025" / f"pkg_month={m}"
            p.mkdir(parents=True, exist_ok=True)
            rows = f"('JID_DUP', '{pkg}', TIMESTAMP '{ts}')"
            if m == "202501":
                rows += f", ('JID_ONLY1', '{pkg}', TIMESTAMP '{ts}')"
            con.execute(f"""
                COPY (SELECT * FROM (VALUES {rows}) t(jid, source_pkg, ingested_at))
                TO '{(p / "data.parquet").as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)
            """)

    # 2. 驗證第 5 項：hive_partitioning=true 自動帶出 3 個分區鍵且無衝突
    cols = con.execute(f"""
        DESCRIBE SELECT * FROM read_parquet('{base.as_posix()}/judgments/**/*.parquet', hive_partitioning=true)
    """).fetchall()
    print("Schema:", [(c[0], c[1]) for c in cols])

    # 3. 驗證第 1 項：鎖定 v1.0.0 後，dup_jids 應為 1（僅 JID_DUP），不會把 v1/v2 算成重複
    dup = con.execute(f"""
        SELECT COUNT(*) AS dup_jids, COALESCE(SUM(n) - COUNT(*), 0) AS extra_rows
        FROM (
            SELECT jid, COUNT(*) AS n
            FROM read_parquet('{base.as_posix()}/judgments/**/*.parquet', hive_partitioning=true)
            WHERE extractor_version = 'v1.0.0'
            GROUP BY jid HAVING n > 1
        )
    """).fetchone()
    print("Dup check (expect (1, 1)):", dup)

    # 4. 驗證第 2 項：judgments_latest 與單筆全文取版應選到 202503
    latest = con.execute(f"""
        SELECT jid, source_pkg, pkg_month, extractor_version
        FROM read_parquet('{base.as_posix()}/judgments/**/*.parquet', hive_partitioning=true)
        WHERE extractor_version = 'v1.0.0' AND jid = 'JID_DUP'
        ORDER BY pkg_month DESC, ingested_at DESC
        LIMIT 1
    """).fetchone()
    print("Latest (expect 202503):", latest)
```

* **預期結果**：
  * `Schema` 正常帶出 `extractor_version`、`pkg_year`、`pkg_month`（無欄位重複或型別衝突）。
  * `Dup check` 回傳 `(1, 1)`。
  * `Latest` 取到 `source_pkg='202503'`、`pkg_month=202503`（註：Hive 分區目錄帶出的 `pkg_month` 型別為 `BIGINT` 或 `VARCHAR`，可一併確認實際回傳型別）。

---

## 複核紀錄（由 Claude Code 填寫）

* **複核日期**：2026-12-13
* **複核版本**：`4898bfa`（agy 修正 commit `49c2533`）
* **實測環境**：Windows 11、Python 3.12、DuckDB `2.0.1`（隔離虛擬環境，測試資料置於系統暫存目錄，執行後自動刪除）

| 項目 | 複核結果 | 複核 commit | 備註 |
| :--- | :--- | :--- | :--- |
| 1 | ✅ 通過 | `4898bfa` | 實測鎖定版本後 `Dup check = (1, 1)`，符合預期；對照組不鎖版本為 `(2, 4)`（誤報），證實此修正必要。 |
| 2 | ✅ 通過 | `4898bfa` | 表 4 已含 `source_pkg`、`ingested_at` 與取版規則；實測 `JID_DUP` 取到 `202503`，`judgments_latest` view（`QUALIFY` 寫法）結果正確。 |
| 3 | ✅ 通過 | `4898bfa` | TIP 第 1 點已區分全文表／衍生表；第七節範例 0～3 皆已鎖定 `extractor_version`。 |
| 4 | ✅ 通過 | `4898bfa` | TIP 第 4 點與第八節前提 3 已明訂「舊版凍結、僅重算目前版本、記錄於 manifest／log」。 |
| 5 | ✅ 通過 | `4898bfa` | 實測 3 個分區鍵正常帶出，無衝突。**補充發現**：若檔案內也寫入 `extractor_version` 且與目錄值不同，DuckDB **不報錯、直接以目錄值覆蓋**（檔案 `v1.0.0` → 讀出 `v9.9.9`），屬靜默錯誤，故「只存於分區路徑」的規定是必要的，轉檔程式務必遵守。 |

### 補充事項（非阻擋，供後續實作參考）

* **分區鍵型別**：DuckDB 自動推斷 `pkg_year`、`pkg_month` 為 `BIGINT`、`extractor_version` 為 `VARCHAR`。`ORDER BY pkg_month DESC` 以數值排序結果正確；若日後 `pkg_month` 出現非數字值（例如把 `202501_Update1` 誤當目錄名），型別推斷會改變，請確保目錄名稱只用 `YYYYMM`，`Update` 資訊只存於 `source_pkg` 欄位。

**結論：第 1～5 項全數驗收通過，本工作清單結案。**
