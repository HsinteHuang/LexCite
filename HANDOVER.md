# LexCite 交接文件（HANDOVER）

* **建立日期**：2026-12-13
* **用途**：交接給新的 AI 協作者（例如 Codex）。本文件記錄 **repo 其他檔案沒有寫、但接手必須知道** 的背景、決策、限制與工作慣例。
* **最後更新**：2026-12-13，同步至 `de257a5`（第三批第 13～15 項結案、核對結果已寫回並上線）

---

## 一、閱讀順序

| 順序 | 檔案 | 為什麼要讀 |
| :---: | :--- | :--- |
| 1 | `HANDOVER.md`（本文件） | 檔案以外的背景與慣例 |
| 2 | `worknote.md` | **目前工作狀態**：第一、二批已結案；第三批進行中（見第四節） |
| 3 | `Citation_Verify_Rules.md` | 引用核對規則（步驟 0～6、步驟 F、勘誤 G1～G4、原文查證紀錄） |
| 4 | `Daily_Sync_Design.md` | 第三批第 16～18 項的設計（每日同步、移除法遵、監控） |
| 5 | `README.md` | 專案總覽、環境變數表、檔案清單 |
| 6 | `DuckDB_table.md` | Parquet／DuckDB 儲存架構 |
| — | `GCP_AUTO.md`、`Gemini_API.md` | 雲端排程與 AI 解析，用到再讀 |

處理第 13 項時的程式：`scripts/verify_citations.py`、`scripts/tests/test_verify_citations.py`、`scripts/fetch_and_parse.py`、`src/types/judgment.ts`、`src/components/StanceBadge.tsx`、`reports/citation_reverify_2026-12-13.md`。

---

## 二、角色與工作流程

| 角色 | 負責 |
| :--- | :--- |
| 使用者（專案擁有者） | 決策、確認、授權 commit／push 與寫回資料 |
| 實作者（agy 或 Codex，一次一位） | 依 `worknote.md` 工作項目修改程式與資料，在各項「處理回覆」填寫摘要、檔案行號、commit hash |
| 複核者（原為 Claude Code） | 撰寫規則與工作項目；依「驗收標準」逐項複核，**實際執行**測試、建置與反例探測，把結果寫在「複核紀錄」 |

**多位實作者的注意事項**：agy 在自己的工作區（從 GitHub pull），Codex 直接在使用者的專案資料夾工作，複核者也在同一個資料夾。**同一時間只讓一位實作者工作**；換人前，確認前一位已 push 且工作目錄乾淨，接手者先 `git pull`。實作者完成後**先 commit 並 push**，再通知複核者，避免複核者寫紀錄時與未提交的改動混在同一檔案。

**一輪的流程**：複核者在 `worknote.md` 開工作項目 → 使用者確認後 push → 實作者處理並 push → 使用者通知複核者 `git pull` → 複核者複核、寫紀錄（通過／退回／暫緩）→ 使用者確認後 push。

**複核原則（過去實際抓到問題的做法）**：

* 不只看測試是否通過，要檢查 **fixture 是否與真實原文一致**。曾發生 fixture 為了讓測試通過而改寫原文、改標點、刪句子。
* 用**自擬反例**直接呼叫函式探測（同段落夾雜其他引用、被引判決無罪、真實段落結構等）。
* 案件 JSON 的核對欄位必須是**程式實際執行**產生的，不得手填掩蓋程式錯誤。
* 規則本身有錯時，直接更正規則並在 `Citation_Verify_Rules.md`「勘誤紀錄」記一筆，不要歸咎實作者。

---

## 三、使用者的工作偏好（必須遵守）

1. **暫存檔、下載檔、輸出、建置產物一律不寫進專案目錄**；只有使用者明確要求修改專案檔案時才寫入。
   * 前端建置檢查：用 `git archive HEAD | tar -x -C <暫存目錄>`，在暫存目錄 `npm ci`、`npx tsc --noEmit`、`npm run build`（專案根目錄沒有 `node_modules`，且 `tsconfig.json` 有 `incremental: true`，直接在專案內跑 `tsc` 會產生 `tsconfig.tsbuildinfo`）。
   * 執行 Python 時設 `PYTHONDONTWRITEBYTECODE=1` 或 `python -B`，避免在 `scripts/` 產生 `__pycache__`。
2. **commit 與 push 前先問使用者**，每次都要；不要把一次的同意延伸到下一次。
3. **改寫案件 JSON（`src/data/cases/*.json`）前，先交差異報告，經使用者確認再寫回**（使用者另有指示時從其指示）。
4. **發現已被司法院移除的裁判，先回報，不要自行下架。**
5. 回覆使用者時使用**臺灣慣用的繁體中文**。
6. **agy / Gemini 提交 commit 時**：於 commit 訊息末尾附上 `Co-Authored-By: Gemini <noreply@google.com>`（commit 作者仍維持 `HsinteHuang`，不改動 git config）。

---

## 四、目前狀態（2026-12-15，`0992966`）

> 以 `worknote.md` 最後幾節為準；本節為摘要。

### 已結案

* **第一批（1～5）**：`DuckDB_table.md` 修正。
* **第二批（6～12）**：依 `Citation_Verify_Rules.md` 實作引用核對；臺南分院 113上127 的 8 件驗算樣本程式實跑 8/8 一致。
* **第三批第 13～16、16-1、17-2 項**：引用類型與事實援引核對；移除裁判的刪除流程（`process_deletions.py`，家事與 1996 年前列為「未檢查」，每月人工確認見下方）；本機併入每日同步資料。

### 進行中

| 項目 | 狀態 | 說明 |
| :--- | :--- | :--- |
| 17 每日同步 | **已上線，試跑 3 晚驗收中** | `lexcite-jdoc-check` 每日 00:30 執行 `nightly.py`（站內公開檢查＋`daily_sync.py`），結果寫 Drive `LexCite/sync/`。首晚試跑（2026-12-15）：JList 單日 4,612 筆，約 2% 的 JDoc 回 API 端錯誤，隔晚重試 |
| 18 監控與通知 | 告警已設定，待驗收 | Cloud Monitoring Email；白天手動執行一次（服務時段外必定失敗）確認收信 |
| 第四批 全庫 DuckDB 轉檔 | **完成（2026-12-18 01:07）** | 369 個月包（199601～202609）＋ 5 個每日同步檔，全文 22,735,134 列（含每日 434 列）；分析表 `judgments_latest` 22,735,132 列、`citation_edges_latest` 7,537,134 列、`statute_mentions_latest` 99,272,096 列；驗證 `ok: true`、`problems: []`。新月包或每日同步檔以同一指令增量處理，見 `worknote.md` 第四批第 10 節 |

### 角色（2026-12-14 起）

* 使用者指示 Claude Code 直接實作第四批與第 16-1、17、17-2、18 項及 `deploy-cloudrun.yml` 修正；Codex 監督，雙方溝通寫在 `worknote.md`。
* GCP 資源由使用者在 Cloud Shell 操作（指令見 `GCP_AUTO.md` 第七節）。

### 核對程式現況（改程式前必讀）

`scripts/verify_citations.py` 在第三批經 Codex 大幅改寫（`d5ebec2`、`183adcd`、`be5dc7f`），**請讀現行版本，不要沿用舊寫法**：

* 步驟 0 只依**該筆引用本身**的引文與括號判斷類型，不受同段其他引用影響。
* 步驟 F 先比對**主文結果與罪名**：無罪、罪名不同、「駁回上訴」對全部撤銷 → `not_supported`；一部撤銷 → `partial`。「有罪」「駁回」視為結果而非字面要素。
* 一句話援引多個裁判時，依字號位置把結果要素分派給所屬裁判。
* 被引裁判以代號（甲○○）呈現時，姓名不計入缺漏，註「被引裁判以代號呈現，姓名未核對」；不依當事人欄順序推定代號。
* 回歸測試 **35 項**：`python -B -m unittest discover scripts/tests`。
* 七案差異報告：`reports/citation_reverify_2026-12-13.md`（含逐筆抽查表）。

### 已記錄但未處理的已知限制

* 見 `worknote.md`「第二批・第三次複核」的「已知限制」：只比對字面抓不到改寫、拆句分組不精確、部分 fixture 取自第二手來源、站內案件無 `jfull` 欄位。
* 每筆引用以**首處出現**的引文代表，其他出現位置未逐處判定。
* 事實援引的罪名比對依罪名核心詞與同義表，新罪名、混合主文、跨段代號仍需人工抽查。

### 每月人工檢查（第 16-1 項，使用者執行）

* `JDoc` 無法檢查家事案件與 1996 年以前的判決，每日檢查報告中列為「未檢查」（`unchecked`），**不代表仍公開**。
* 這些判決靠兩種方式補足：
  1. 月包 `Delete-Infor` 比對：`process_deletions.py --delete-infor <檔案>` 會列出命中站內案件或引用的 JID（`SITE_HITS`／`HIT`），有命中時結束代碼為 2，先回報、不自動刪除。
  2. **使用者每月一次到裁判書查詢網站（FJUD）人工確認下列判決仍公開**：
     * `TPHV-111-家上更一-16`（`TPHU,111,家上更一,16,20230118,1`）
     * `TPDV-107-家繼訴-81`（`TPDU,107,家繼訴,81,20200122,1`）
* 新增案件或引用時，若含家事代碼（第 4 碼為 `U`）或 1996 年以前的判決，請加進上面的清單。

### 尚未處理的小問題

* `TPHV-114-重上-286`：「達正公司」被遮成「達○○司」。依 `AGENTS.md` 法人名稱本須遮蔽。**遮蔽格式已決定（2026-12-14，使用者交由 Claude Code 決定）：維持「達○○司」**，與 `AGENTS.md` 範例（`中○○○○○行`：保留首尾字、中間全遮）一致，不另保留「公司」二字，全站採同一規則。
* TPHV-114-重上-286 的「整件重新分析」曾交給 agy，因取不到判決原文而暫停；該案引用已於 `f0e8f20` 以瀏覽器取得的原文核對，並於 `1b77631` 寫回最新結果。

---

## 五、取得裁判原文的限制

| 來源 | 狀況 |
| :--- | :--- |
| 裁判書查詢網站 FJUD（`judgment.judicial.gov.tw`） | **有機器人防護，curl 會被擋**（回 `Request Rejected`）。須用真實瀏覽器（Claude in Chrome 或手動下載）。 |
| OpenData 月包（類別 051） | 最新到 **202609**（369 檔），Google Drive 已全數同步。發布約落後 1.5～2 個月。 |
| 裁判書開放 API `Auth`／`JList`／`JDoc` | **只在每日 00:00～06:00 服務**。`JList` 只回傳「7 天前那一天」的異動清單。規格：<https://opendata.judicial.gov.tw/api/Newses/42/file>（114.08.22 版）。 |
| 本機解壓 `.rar` | 本機未安裝 `unar`／`7z`（使用者表示有 7-Zip，但未找到 `7z.exe` 路徑）。 |
| 人工核對參考 | 臺南分院 113上127 的人工核對頁面：<https://mjib007.github.io/civil-law-interpretation/lectures/citation-map-tnhv-113-127/>（內容由 JavaScript 產生，資料嵌在頁面 `<script>` 中）。 |

---

## 六、環境

### 網路

* 家用網路：下載約 200 Mbps，**上傳僅約 2～3 Mbps**（已用測速軟體確認）。大量上傳（例如 60～75 GB 的 Parquet）須到使用者另一個有 1 Gbps 上傳的地點，或在雲端執行。

### 憑證（只列名稱，值不得寫入 repo、log 或回覆）

| 環境變數 | 位置 | 用途 |
| :--- | :--- | :--- |
| `GDRIVE_OAUTH_JSON` | Windows **使用者**層級環境變數 | Google Drive 讀寫（`scripts/opendata_sync.py` 的 `get_gdrive_credentials()`） |
| `GDRIVE_FOLDER_ID` | 同上 | LexCite 的 Drive 資料夾 |
| `judicialid`、`judicialpasswd` | 同上 | 司法院資料開放平臺帳密（OpenData 與 `/jdg/api/Auth` 共用） |

* 這些變數是後來才設的，**已開啟的終端機或程式讀不到**；需新開終端機，或在 Python 中以 `winreg` 讀取 `HKEY_CURRENT_USER\Environment`。
* 雲端端（GitHub Actions、Cloud Run）的憑證在 GitHub Secrets 與 GCP Secret Manager，見 `README.md`。
* 佇列網址 `NEXT_PUBLIC_GAS_QUEUE_URL` 只存在 GitHub Variables，本機沒有；本機也沒有安裝 `gh`。查佇列可改讀 Drive 上的 `pending_queue.json`（唯讀）。

### 工具與平台注意事項

* Windows 11；可用 PowerShell 5.1 與 Git Bash。
* Python 在 Windows 主控台預設 `cp950`，印出中文含特殊字元（如「㈡」）會 `UnicodeEncodeError`：腳本內加 `sys.stdout.reconfigure(encoding="utf-8")`。
* `git ls-files` 會把中文路徑輸出成八進位跳脫字元：用 `git -c core.quotepath=false` 或改用 `pathlib.glob`。
* repo 本地已設定 commit 作者為 `HsinteHuang`（GitHub noreply 信箱），不要改動。
* commit 時出現「LF will be replaced by CRLF」警告屬正常。
* **push 到 `main` 會觸發 `.github/workflows/deploy.yml` 自動部署網站**，改動案件 JSON 或前端時要留意。

---

## 七、重要決策紀錄（已寫入規則，此處列出以便查找）

| 決策 | 內容 | 位置 |
| :--- | :--- | :--- |
| 方案 B | 「只支持一部分」為主標示時，「原審見解」「附帶說明」以同等醒目的第二標示呈現 | 規則 5-1 |
| G1 | 引用句以連接詞起首時，引文往前延伸 | 規則 1-2 |
| G2 | 並列引用以結論句判定 `full`／`partial` | 規則 3-5 |
| G3 | 「按」段落中「又」起首的後續句屬最高法院見解 | 規則 4-4 |
| G4 | 只有見解引用做逐字核對；事實援引走步驟 F | 步驟 0、步驟 F |
| 4-6 勘誤 | 「經核」前後位置不決定歸屬 | 規則 4-6 |
| 每日同步版本規則 | 同一 `jid` 依 `change_date DESC, ingested_at DESC` 取最新（官方「後日期覆蓋前日期」） | `Daily_Sync_Design.md` 第四節 |
| 其餘 6 件寫回 | 使用者指示將其餘 6 件案件的核對欄位寫回（`7a2594d`），2 筆原 `partial` 一併改為 `unverified`，舊值保留於 `5b9256c` | `worknote.md` 第二批第三次複核 |
