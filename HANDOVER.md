# LexCite 交接文件（HANDOVER）

* **建立日期**：2026-12-13
* **用途**：交接給新的 AI 協作者（例如 Codex）。本文件記錄 **repo 其他檔案沒有寫、但接手必須知道** 的背景、決策、限制與工作慣例。
* **最後同步 commit**：`359bd66`（建立本文件前）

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
| 實作者（原為 agy） | 依 `worknote.md` 工作項目修改程式與資料，在各項「處理回覆」填寫摘要、檔案行號、commit hash |
| 複核者（原為 Claude Code） | 撰寫規則與工作項目；依「驗收標準」逐項複核，**實際執行**測試、建置與反例探測，把結果寫在「複核紀錄」 |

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

---

## 四、目前狀態（2026-12-13）

### 已結案

* **第一批（1～5）**：`DuckDB_table.md` 修正。
* **第二批（6～12）**：依 `Citation_Verify_Rules.md` 實作引用核對；臺南分院 113上127 的 8 件驗算樣本程式實跑 8/8 一致。

### 第三批（進行中）

| 項目 | 狀態 | 說明 |
| :--- | :--- | :--- |
| 13 引用類型與事實核對 | ⚠️ 退回 | 探測出 P1～P3，詳見 `worknote.md`「第 13 項探測結果與修正要求」。**P3 最嚴重**：被引判決主文為無罪，仍判「事實相符」 |
| 14 全案差異報告 | ⏸ 暫緩 | 等第 13 項修正後重跑；**尚未寫回 JSON** |
| 15 收緊「又」的歸屬判斷 | ✅ 通過 | |
| 16 移除裁判的刪除流程（法遵） | 未開始 | 須於第 17 項之前上線 |
| 17 JList＋JDoc 每日同步 | 未開始 | 先試跑 3 晚，回報規模後由使用者決定 |
| 18 同步監控與通知 | 未開始 | 通知方式需先與使用者確認 |

### 已記錄但未處理的已知限制

見 `worknote.md`「第二批・第三次複核」的「已知限制」：只比對字面抓不到改寫、拆句分組不精確、部分 fixture 取自第二手來源、站內案件無 `jfull` 欄位。

### 尚未處理的小問題

* `src/data/cases/TPHV-114-重上-286-20261103-1.json`：去識別化把「達正公司」遮成「達○○司」，疑似把公司名當人名遮蔽。是否需遮蔽公司名，待使用者決定。
* TPHV-114-重上-286 的「整件重新分析」使用者已交給 agy，但因取不到判決原文而暫停（見第五節）；`f0e8f20` 後該案引用已由瀏覽器取得的原文核對過。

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
