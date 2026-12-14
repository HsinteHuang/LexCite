# LexCite

台灣司法判決書引用脈絡與見解立場圖譜（純靜態網站平台，部署於 GitHub Pages）。

---

## 一、系統架構與資料來源規則

1. **純靜態架構（SSG）**：採用 Next.js (`output: "export"`) + TypeScript + Tailwind CSS + `@xyflow/react`，無後端伺服器與資料庫，所有案件資料以 JSON 存放於 `src/data/cases/*.json`。
2. **原始 PDF 不入 Repo**：司法院 PDF 僅於本機／工作環境暫存供 `PyMuPDF` 產圖使用，**不納入 Git 儲存庫**。
3. **外部閱讀連結規範**：
   * **線上閱讀**與 **PDF 閱讀**按鈕一律指向**司法院裁判書查詢系統**（`judgment.judicial.gov.tw`）。
   * 若該裁判在司法院無提供電子 PDF 檔（`fjudPdfUrl: null`），介面**不顯示 PDF 按鈕**。
4. **搜尋引擎阻擋**：全站設定 `<meta name="robots" content="noindex, nofollow">` 與 `public/robots.txt`（`Disallow: /`），防止搜尋引擎收錄。

---

## 二、入口網址驗證與 Google Drive 佇列機制

1. **網址白名單驗證**（`src/components/CaseDirectory.tsx`）：
   * 貼上網址時僅接受 `judgment.judicial.gov.tw/FJUD/data.aspx`（或 `/LAW_Mobile_FJUD/FJUD/data.aspx`）且具合法 `ty=JD`（或未指定）與有效 `id` 結構之連結；非司法院網址直接以錯誤訊息阻擋。
2. **GAS + Google Drive 免登入佇列**（`gas/Code.gs`、`scripts/gdrive_queue.py`）：
   * 設定 Repository Variable `NEXT_PUBLIC_GAS_QUEUE_URL` 後，訪客**免登入 GitHub** 即可於首頁一鍵送出未收錄判決至 Google Apps Script Web App，寫入 Google Drive 資料夾內的 `pending_queue.json`（若未設定則自動退回 GitHub Issues `pending` 佇列）。
   * **安全防護**：GAS 端採 `LockService` 鎖定併發寫入，嚴格驗證司法院網址與 `JID` 格式、自動去重並限制待處理上限 200 筆；更新狀態（`mark_graphed` / `mark_waiting_archive` / `mark_done` / `mark_failed`）需通過 GAS 指令碼屬性 **`ADMIN_KEY`** 驗證。
3. **首頁即時佇列面板**：
   * 首頁「Google Drive 待解析佇列」可即時展開與重新整理，依序顯示 **`排隊中`（`pending`）**、**`待資料庫收錄`（`waiting_archive`，附註缺檔月份）** 與 **`初版已建圖（待補截圖）`（`graphed`，附案件直連）**。

---

## 三、判決書解析與立場分類規則

1. **案號抽取與過濾**：
   * 支援「`年度`」與舊判例「`年`」（如 `112年度台上字第1663號`、`40年台上字第86號`）。
   * 自動展開頓號合併案號（如 `112年度台上字第1663、5249號` 拆分為兩筆）。
   * 排除非法院裁判字號（檢察署 `偵字`、行政機關函文、卷宗頁碼）。
2. **判決書結構路標**：
   * **原審見解起訖**：`原審以` ～ `為其心證之所由得`（或 `為其判斷之基礎`）。
   * **本院判斷分水嶺**：`本院的判斷` / `得心證之理由`；網頁上的 **「判決理由」** 區塊內容出處嚴格限定為 **`得心證之理由`**（刑事一審則對應實體認定理由）。
   * **句型路標**：`按`（法理大前提起手式）、`經核`（審查結論）、`末查`（文末補充）。
3. **引用類型與立場分類準則**（詳見 `Citation_Verify_Rules.md`）：
   * **步驟 0 引用類型（`citationType`）**：依規則 0-1～0-5 由上而下判定 `procedural`（前審歷程）、`doctrine`（見解引用，走步驟 1～5 逐字核對）、`fact`（事實援引，走步驟 F 事實核對）、`record`（卷證引用）與 `unknown`。
   * **見解立場（`primaryStance`）與方案 B 第二標示**：
     * **見解相符**（`aligned`，翡翠綠 `#10b981`）：法院純粹援引該判決意旨作為論據（如「意旨參照」），未對其提出反對、限縮或不同見解。
     * **部分支持**（`partial`，琥珀黃 `#f59e0b`）：法院對該判決提出限縮、區別或僅援引部分見解；若屬引自「原審見解（`lower_affirmed`）」或「附帶說明（`obiter`）」，於前端以同等醒目的第二標示呈現。
     * **原審見解**（`indirect_lower`，天空藍 `#0ea5e9`）：出現於前審判決引述、原審區塊或審查維持／撤銷原判決之段落。
     * **查無引文／未核對**（`not_found`／`unverified`）：無法取得全文時嚴格標為 `unverified`，不預設為 `aligned`。
   * **事實援引核對（`factSupport`）**：對 `fact` 類型核對主文結果（有罪／無罪／駁回／全部或一部撤銷）、罪名核心詞與要素，標示為 `supported`（事實相符）、`partial`（部分相符）、`not_supported`（事實不符）或 `unverified`（未核對）；若被引裁判以代號（如甲○○）去識別化，姓名不計入缺漏並加註說明。
4. **重複引用合併**：同一判決於本案出現多處時，階層圖合併為單一節點，點擊彈窗內依序列出第 1 處、第 2 處…引用原文與對應截圖。

### 進階分析與擴充規則（實務邊界規範）
1. **見解不符／區別不採**：當事人援引之裁判若經法院明確認定「與本件情形有別，自難比附援引」或「尚無足採」，未來可獨立區分為第 4 類（玫瑰紅），避免與「部分支持」混同。
2. **一部維持、一部廢棄**：上訴審對同一份原審判決為「部分維持、部分廢棄」時，優先歸類為 **部分支持**，並於彈窗註明維持與廢棄範圍。
3. **大法庭、憲法法庭與釋字識別**：案號解析需涵蓋 `台上大字`、`台抗大字`、`憲判字` 與 `釋字第 ○○ 號`，並依類別標註高度拘束力來源（釋字／憲判字導向憲法法庭官網）。
4. **前審發回意旨區分**：更審判決所引用之本案前次「最高法院發回判決」，於規則中標註為具備拘束力之前審發回意旨。
5. **非實體裁判排除清單**：除檢察署 `偵字`、行政函文、卷宗頁碼外，一併排除強制執行（`司執`）、調解（`調`）、單純訴願／行政處分字號，僅保留與實體爭點或法律見解相關之裁判、判例、大法庭與憲法解釋。

---

## 四、版面與視覺呈現規範

1. **案件專頁區塊順序（圖譜優先）**：
   * 基本資訊與 4 張統計卡 → 同色系 **各類別判決字號圖卡**（字號均附判決日期） → **三層階層圖譜** → **爭點／論點雙欄** → **判決理由**。
2. **三層階層圖譜**（`src/components/CitationGraph.tsx`）：
   * 由左至右展開：**第 0 層（本案判決） → 第 1 層（論點＋適用法條標籤） → 第 2 層（各論點引用之判決書）**，支援依立場篩選。
3. **判決理由設計**（`src/app/cases/[slug]/page.tsx`）：
   * 項目符號採用 **`§ 01`、`§ 02`… 實線外框透明底色徽章**＋左側垂直時間軸線，每段內嵌對應的重點截圖（支援點擊放大）。
4. **引用內容彈出視窗**（`src/components/CitationModal.tsx`）：
   * 顯示立場徽章、案號與判決日期、引用重點說明、**對應爭點**、**對應論點**、各處引用原文段落＋**判決書畫重點截圖**（支援 Lightbox 放大），底部固定顯示司法院線上閱讀（及有電子檔時顯示線上 PDF 閱讀）。

---

## 五、PyMuPDF 截圖劃記與編碼規則

腳本位置：`scripts/highlight_pdf.py`

1. **保存路徑與檔名編碼規則**：
   * 目錄：`public/screenshots/<本案slug>/`
   * 檔名：`<被引用判決ID或REASON-XX>__p<兩位數頁碼或跨頁起訖>__o<第幾處>.png`
   * 範例：`TPSV-95-台上-2653__p08__o1.png`、`TPSV-109-台上-2488__p08-09__o1.png`、`REASON-04__p17-18__o1.png`
2. **局部上下文裁切與跨頁拼接**：
   * 以 `dpi=200` 裁切目標段落及其上下鄰近上下文。
   * 跨頁段落以 `Pillow` 垂直無縫拼接為單張圖片。
3. **視覺劃記規則**：
   * **整段範圍**：左側實線邊條＋淡色半透明外框，顏色與分類圖卡一致（見解相符＝綠、部分支持＝黃、原審見解＝藍、判決理由＝靛藍）。
   * **理由編號**：左側留白區以 **黑色虛線圓圈** 標註理由數字（`1`、`2`、`3`、`4`…）。
   * **螢光筆**：半透明螢光筆僅標註**實際引用的法理內文**（不含括號與判決字號）。
   * **引用字號底線**：所有引用的判決字號（包含同段出現的其他相關字號）一律以 **1.8pt 實線底線** 依各自所屬類別顏色標記。
4. **個資與法人名稱去識別化（強制執行）**：
   * 案件 JSON（`overview`、`issues`、`arguments`、`reasoning`、`citations` 摘要與 `excerpt`）及所有 PyMuPDF 截圖中的**自然人**（當事人、繼承人、證人、律師、關係人）與**法人**（公司、銀行、事務所、基金會等）名稱，一律須以 `○` 遮罩中間字元（如 `李○輝`、`中○○○○○行`）。
   * `scripts/highlight_pdf.py` 已內建 `extract_redact_names_from_doc()`，於 `redact_names=None` 時預設自動抽取並繪製 `○` 遮罩；若內文出現非典型稱謂或簡稱，呼叫端應額外傳入 `redact_names` 補充名單合併遮罩。

---

## 六、雲端與自動化管線（GCP + GitHub Actions + clasp）

1. **開放平臺月包同步至 Google Drive（GCP 台灣彰化機房 `asia-east1`）**：
   * 因 `opendata.judicial.gov.tw` 阻擋海外雲端 IP，每月自動化同步由 **GCP Cloud Run Job（`lexcite-opendata-sync`，`asia-east1`）＋ Cloud Scheduler**（每月 20 日台灣時間 04:00）執行 `scripts/opendata_sync.py`（`Dockerfile` 部署）。
   * 透過 GCP Secret Manager 管理 `OPENDATA_USER`、`OPENDATA_PWD` 與個人帳號 **OAuth 2.0 Refresh Token（`GDRIVE_OAUTH_JSON`）**，將 `.rar` 上傳至個人 Google One 空間（不存入 Repo）。
   * `scripts/opendata_sync.py` 支援 `--list`（全庫容量估算）、`SYNC_LIMIT`（雲端批次補檔）與 `--download-dir <目錄>`（本機 Windows 斷點續傳批次下載，採 `.part` 暫存與失敗自動重試 3 次）。
   * `.github/workflows/sync-opendata-gdrive.yml` 已移除排程，僅保留手動／台灣自架 Runner 備用。
2. **兩段式待處理佇列建圖**（`.github/workflows/process-queue.yml`、`scripts/process_gdrive_queue.py`）：
   * **第一階段（GitHub Actions 每 2 小時自動執行）**：最優先向 GAS 確認是否有 `pending` / `waiting_archive` 案件（無案件時約 3 秒結束）；有案件時依 `JID` 年月從 Google Drive 抓對應月份 `.rar`（以 `lsar` / `unar` 僅解出該筆 JSON），透過 `fetch_and_parse.py` 產出初版三層關聯圖推上網站並標記 `graphed`；若該月份 `.rar` 尚未收錄且無夜間 API 憑證，則標記為 `waiting_archive`（`待資料庫收錄`）並持續追蹤。
   * 需設定 Variable `NEXT_PUBLIC_GAS_QUEUE_URL` 與 Secrets：`GAS_ADMIN_KEY`、`GDRIVE_SERVICE_ACCOUNT_JSON`（或 `GDRIVE_OAUTH_JSON`）、`GDRIVE_FOLDER_ID`（選用備援：`JUDICIAL_API_USER`、`JUDICIAL_API_PASSWORD`）。
   * **第二階段（深度語意複核＋PyMuPDF 截圖）**：於工作環境以真實瀏覽器取得司法院電子 PDF 補齊畫重點截圖、依標準 B 精修立場與「得心證之理由」後結案為 `done`。
3. **夜間裁判公開狀態檢查與法遵刪除**（`.github/workflows/check-jdoc-public.yml`、`scripts/process_deletions.py`）：
   * 每日臺灣時間 `00:30`（`16:30 UTC`）透過 GitHub Actions Workload Identity Federation（WIF）免金鑰觸發 GCP `asia-east1` 的 Cloud Run Job `lexcite-jdoc-check`，唯讀檢查站內案件與其引用於司法院系統是否仍公開（完整報告僅寫入 GCP 私有日誌，不印出於公開 Actions log）。
   * 支援偵測 `JDoc`「查無資料」與 OpenData `Delete-Infor`，執行本地全文／`jid_index` 清除、他案引用去連結與摘錄遮蔽及 `deletion_log` 紀錄（網站案件下架須顯式傳入 `--apply`，預設僅回報）。
4. **GAS 自動化部署**（`.github/workflows/deploy-gas.yml`）：
   * 當 `gas/**` 有異動推上 `main` 時，透過 `@google/clasp` 自動 `push` 並原地更新同一個 Web App 部署（維持固定網址）。需設定 Secrets：`CLASP_RC_JSON`、`GAS_SCRIPT_ID`、`GAS_DEPLOYMENT_ID`。
5. **Actions 執行紀錄自動清理**：
   * 既有 6 條工作流程（`deploy.yml`、`deploy-gas.yml`、`process-queue.yml`、`sync-opendata-gdrive.yml`、`gdrive-inventory.yml`、`build-jid-index.yml`）皆已設定 `actions: write` 權限，於每次執行結束後自動刪除較舊紀錄，**僅保留最近 5 筆已完成紀錄**。

---

## 七、本地開發與建置

```bash
npm install
npm run dev    # 本地預覽
npm run build  # 產出靜態檔案至 ./out
```

---

## 八、本地判決資料每月檔案同步（Windows）

若希望透過家用台灣網路直接下載司法院 OpenData 裁判書 `.rar` 至本機目錄（以環境變數 `LEXCITE_ARCHIVE_DIR` 指定，例如獨立磁碟目錄或 Google Drive 掛載目錄），可使用 `scripts/opendata_sync.py`：

1. **環境變數支援**：程式自動讀取 `OPENDATA_USER` / `OPENDATA_PWD`（若未設定則自動改讀 `judicialid` / `judicialpasswd`）；建議於 Windows 使用者環境變數設定 `LEXCITE_ARCHIVE_DIR`（本機 `.rar` 目錄）、`LEXCITE_PARQUET_DIR`（Parquet 目錄）及 `PYTHONUTF8=1`（確保中文路徑相容）。
2. **歷史全庫批次下載（斷點續傳）**：
   ```powershell
   python scripts/opendata_sync.py --download-dir "$env:LEXCITE_ARCHIVE_DIR"
   ```
   * 採 `.part` 暫存寫入，完成後才更名為 `.rar`，並自動跳過已存在的檔案；單檔失敗自動重試 3 次。
   * 若 `LEXCITE_ARCHIVE_DIR` 設為 Google Drive 電腦版掛載目錄，建議下載期間先暫停即時同步，待全部下載完成後再恢復，避免上傳 `.part` 暫存檔。
3. **本地每月增量同步（只抓最新 1 個月）**：
   ```powershell
   $env:SYNC_LIMIT = "1"
   python scripts/opendata_sync.py --download-dir "$env:LEXCITE_ARCHIVE_DIR"
   ```
   * 若搭配 Windows 工作排程器定期執行，亦可直接呼叫 `scripts/run_opendata_sync.bat`（搭配 `scripts/.env.sync` 設定，紀錄會寫入 `scripts/sync.log`）。
4. **比對本機檔案與司法院 OpenData 是否完全相符（不重新下載）**：
   ```powershell
   python scripts/opendata_sync.py --verify-dir "$env:LEXCITE_ARCHIVE_DIR"
   ```
   * 以多執行緒 `HEAD` 請求快速核對所有月包的**官方檔名（含 Update 版本）、精確位元組大小與壓縮檔檔頭**，列出缺漏、大小不符、過期舊版與殘留 `.part` 檔。若有缺損，重新執行 `--download-dir` 即可自動補抓修復。
5. **從本機以 Google Drive API 8 MB 分塊續傳補傳漏檔**（繞過 Google Drive 電腦版大檔卡關）：
   ```powershell
   python scripts/opendata_sync.py --upload-dir "$env:LEXCITE_ARCHIVE_DIR"
   ```
   * 需設定 `GDRIVE_FOLDER_ID` 與 `GDRIVE_OAUTH_JSON`（或 `GDRIVE_OAUTH_FILE`），不需司法院帳密；會自動跳過雲端已存在檔案，僅將缺漏的 `.rar` 以 8 MB 分塊續傳補上並顯示上傳進度。
6. **唯讀比對本機資料夾與遠端 Google Drive 同步差異**（2 秒檢查，不改動任何檔案）：
   ```powershell
   python scripts/opendata_sync.py --diff-drive "$env:LEXCITE_ARCHIVE_DIR"
   ```
   * 需設定 `GDRIVE_FOLDER_ID` 與 Google 憑證（`GDRIVE_OAUTH_FILE` / `GDRIVE_OAUTH_JSON` / `GDRIVE_SERVICE_ACCOUNT_FILE`），不需司法院帳密；會顯示同步完成百分比、已相符／待上傳／大小不符明細。

---

## 九、從零建置與金鑰設定總覽

> [!IMPORTANT]
> 所有帳號密碼、Token、JSON 憑證皆**嚴禁寫入程式碼或提交至 Git Repo**，請僅存放於下述各平台的 Secrets / 屬性設定中。

### 1. 司法院資料開放平臺
* **設定位置**：[司法院資料開放平臺](https://opendata.judicial.gov.tw/) 申請會員帳號。
* **取得憑證**：`OPENDATA_USER`（帳號）、`OPENDATA_PWD`（密碼）。
* **用途**：同時用於下載月包 `.rar` 及於台灣時間 `00:00～06:00` 呼叫司法院夜間單筆 API（`data.judicial.gov.tw/jdg/api/Auth`）。

### 2. Google Drive 與 Google Apps Script (GAS)
1. **Google Drive 資料夾**：於 Google Drive 建立 `LexCite` 資料夾，從網址列取得資料夾 ID（即 `GDRIVE_FOLDER_ID`）。
2. **部署 GAS Web App**（[script.google.com](https://script.google.com/)）：
   * 新建專案 → 貼入 `gas/Code.gs` →「部署 → 新增部署作業 → 網頁應用程式」（執行身分：**我**、誰可以存取：**所有人**）。
   * 取得 **Web App URL**（`https://script.google.com/macros/s/.../exec`）與 **部署 ID**（`GAS_DEPLOYMENT_ID`）；至左側「專案設定」取得 **指令碼 ID**（`GAS_SCRIPT_ID`）。
   * 於「專案設定 → 指令碼屬性」新增 **`ADMIN_KEY`**（自訂高強度密碼，供結案／更新佇列狀態驗證）。
3. **取得 `clasp` 自動部署憑證**：
   * 至 [script.google.com/home/usersettings](https://script.google.com/home/usersettings) 開啟 **Google Apps Script API**。
   * 本機執行 `npx @google/clasp@2.4.2 login` 授權登入，複製 `~/.clasprc.json` 內容作為 `CLASP_RC_JSON`。

### 3. Google Cloud Platform（GCP 台灣彰化機房 `asia-east1`）
1. **專案與 API**：建立 GCP 專案並連結帳單，啟用 `run.googleapis.com`、`cloudbuild.googleapis.com`、`secretmanager.googleapis.com`、`cloudscheduler.googleapis.com`、`drive.googleapis.com`、`artifactregistry.googleapis.com`。
2. **OAuth 2.0 個人授權（用於寫入個人 Google One 空間）**：
   * 至「Google Auth platform → 目標對象」將發布狀態設為 **「正式環境 (In production)」**（避免 Refresh Token 7 天過期）。
   * 至「API 和服務 → 憑證 → 建立憑證 → OAuth 2.0 用戶端 ID」（類型選 **電腦版應用程式**），取得 Client ID / Secret。
   * 執行 `python3 scripts/opendata_sync.py --auth` 依提示完成授權並產生 `GDRIVE_OAUTH_JSON`。
   * *(選用：若需 Service Account 唯讀 `.rar`，可於「IAM 與管理 → 服務帳戶」建立並下載 JSON，並將該服務帳戶信箱加入 Google Drive 資料夾共用者。)*
3. **Secret Manager 與 IAM 權限**：
   * 於 Secret Manager 建立 5 組 Secret：`OPENDATA_USER`、`OPENDATA_PWD`、`GDRIVE_OAUTH_JSON`、`GAS_ADMIN_KEY`、`GH_PUSH_TOKEN`。
   * 至專案 IAM 賦予 Cloud Run 預設服務帳戶（`<PROJECT_NUMBER>-compute@developer.gserviceaccount.com`）**`roles/secretmanager.secretAccessor`** 角色。
4. **部署 Cloud Run Jobs 與排程**（皆於 `asia-east1`，共用同一份容器映像檔）：
   * `lexcite-opendata-sync`（預設 `CMD`）：搭配 `Cloud Scheduler`（`0 4 20 * *`，`Asia/Taipei`）每月 20 日 04:00 同步 OpenData 月包。
   * `lexcite-night-queue`（`--command python3 --args cloudrun_queue.py`）：搭配 `Cloud Scheduler`（`0 2 * * *`，`Asia/Taipei`）每日凌晨 02:00 處理新判決與截圖並推回 GitHub。
   * `lexcite-jdoc-check`（`--command python3 --args -B,scripts/process_deletions.py,--check-cases`）：由 `.github/workflows/check-jdoc-public.yml` 於每日臺灣時間 00:30 透過 WIF 觸發，唯讀檢查站內案件與引用是否仍公開。

   > [!TIP]
   > **免費額度與費用控管提醒**：
   > * `lexcite-opendata-sync`、`lexcite-night-queue` 與 `lexcite-jdoc-check` 可**共用同一份 Artifact Registry 映像檔**（以 `gcloud run jobs update <job> --image <共用映像檔>` 更新），並刪除舊版 digest 與 `gs://run-sources-lexcite-asia-east1` 建置暫存檔，將 Artifact Registry 總儲存空間維持在每月 **0.5 GB（500 MB）免費額度內**（約 ~298 MB）：
   >   ```bash
   >   gcloud artifacts docker images list asia-east1-docker.pkg.dev/lexcite/cloud-run-source-deploy --include-tags
   >   ```
   > * **預算與上限設定**：於 GCP Console「費用控管 → 預算和上限」建立資源群組（專案選 `lexcite`），服務單選 **`Cloud Run`（`run.googleapis.com`）** 即可設定控管上限；另可於 `https://console.cloud.google.com/billing/budgets` 設定整專案（含儲存／網路）之每月預算 Email 快訊（例如 NT\$100）。

### 4. GitHub 儲存庫設定（`Settings`）
1. **GitHub Pages**：`Settings → Pages → Source` 選 **GitHub Actions**。
2. **Fine-grained PAT（`GH_PUSH_TOKEN`）**：於個人 GitHub `Developer settings → Fine-grained tokens` 建立僅授權 `HsinteHuang/LexCite` 之 **`Contents: Read and write`** Token，存入 GCP Secret Manager。
3. **Actions Variables / Secrets**（`Settings → Secrets and variables → Actions`）：
   * **Variable**：`NEXT_PUBLIC_GAS_QUEUE_URL`（GAS Web App 網址）。
   * **Secrets**（`GCP_WIF_*` 亦可放 Variables）：`GAS_ADMIN_KEY`、`GDRIVE_FOLDER_ID`、`GDRIVE_SERVICE_ACCOUNT_JSON`（或 `GDRIVE_OAUTH_JSON`）、`CLASP_RC_JSON`、`GAS_SCRIPT_ID`、`GAS_DEPLOYMENT_ID`、`GCP_WIF_PROVIDER`、`GCP_WIF_SERVICE_ACCOUNT`。

### 5. 金鑰與設定對照總表

| 名稱 | 產生來源 | 存放位置 | 用途 |
| :--- | :--- | :--- | :--- |
| `OPENDATA_USER` / `OPENDATA_PWD` | 司法院資料開放平臺 | GCP Secret Manager / 本機環境變數 (`judicialid` / `judicialpasswd`) | OpenData `.rar` 同步與夜間 `/JDoc` API |
| `GDRIVE_FOLDER_ID` | Google Drive 資料夾網址 | GCP Env / GitHub Secrets | 指定雲端儲存與佇列資料夾 |
| `GDRIVE_OAUTH_JSON` | GCP OAuth 用戶端 + `--auth` | GCP Secret Manager（可選存 GitHub Secrets） | 以個人 Google One 配額讀寫 Drive |
| `GDRIVE_SERVICE_ACCOUNT_JSON` | GCP 服務帳戶金鑰 | GitHub Secrets | GitHub Actions 讀取 Google Drive `.rar` |
| `NEXT_PUBLIC_GAS_QUEUE_URL` | GAS Web App 部署 | GitHub Variables / GCP Env | 前端與背景讀寫佇列入口網址 |
| `GCP_WIF_PROVIDER` / `GCP_WIF_SERVICE_ACCOUNT` | GCP Workload Identity Federation | GitHub Secrets（或 Variables） | `.github/workflows/check-jdoc-public.yml` 免金鑰觸發 `lexcite-jdoc-check` |
| `ADMIN_KEY` / `GAS_ADMIN_KEY` | 自訂高強度密碼 | GAS 指令碼屬性 / GitHub Secrets / GCP Secret Manager | 保護 `mark_graphed` / `mark_done` 等狀態更新 |
| `CLASP_RC_JSON` | `clasp login` (`~/.clasprc.json`) | GitHub Secrets | GitHub Actions 自動部署 GAS |
| `GAS_SCRIPT_ID` / `GAS_DEPLOYMENT_ID` | GAS 專案設定與部署管理 | GitHub Secrets | 固定更新同一個 GAS Web App |
| `GH_PUSH_TOKEN` | GitHub Fine-grained PAT | GCP Secret Manager | GCP 台灣機房推回 JSON 與截圖至 `main` |
| `LEXCITE_ARCHIVE_DIR` | 使用者自訂本機路徑 | 本機 Windows 環境變數 | 存放司法院 `.rar` 月包之本機目錄 |
| `LEXCITE_PARQUET_DIR` | 使用者自訂本機路徑 | 本機 Windows 環境變數 | 存放 DuckDB／Parquet 轉檔結果之本機目錄 |

---

## 十、專案檔案與功能清冊

### 1. 根目錄與組態檔

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `README.md` | 專案說明文件，涵蓋系統架構、判決解析規則、截圖規範、自動化管線、金鑰設定與檔案清冊。 |
| `AGENTS.md` | AI 開發助理與協作者強制規範（第二階段去識別化、判決理由出處限定、法院校對、原始 PDF 不入庫）。 |
| `HANDOVER.md` | 專案交接文件，彙整角色分工、工作偏好、原文取得限制、環境資訊與重要決策紀錄。 |
| `Citation_Verify_Rules.md` | 引用核對規則（步驟 0 引用類型、步驟 1～5 見解逐字核對、步驟 F 事實援引核對、勘誤 G1～G4 與原文查證紀錄）。 |
| `Daily_Sync_Design.md` | `JList` + `JDoc` 每日增量同步與移除／不公開法遵處理設計文件。 |
| `worknote.md` | 各批次工作清單、處理回覆與複核紀錄。 |
| `Gemini_API.md` | Google Gemini API 申請流程、安全原則、各環境金鑰設定、`google-genai` SDK 測試與模型選用指南。 |
| `GCP_AUTO.md` | GitHub 觸發 GCP Cloud Run Jobs 自動化部署架構比較、最小權限 IAM、WIF 認證與 `lexcite-jdoc-check` 一次性設定指令。 |
| `DuckDB_table.md` | 司法院 30 年裁判書資料儲存與計量分析架構規劃（DuckDB + Parquet 4 表星狀模型、BigQuery 月費試算與 OLTP/OLAP 選型比較）。 |
| `package.json` | 定義專案名稱、相依套件（Next.js、React、`@xyflow/react`、`lucide-react`、Tailwind CSS）與 `dev` / `build` / `start` 指令。 |
| `package-lock.json` | 鎖定 npm 相依套件的精確版本，確保本地與 CI/CD 建置環境一致。 |
| `next.config.ts` | Next.js 設定檔，啟用純靜態匯出（`output: "export"`）、設定 `NEXT_PUBLIC_BASE_PATH` 並關閉圖片最佳化（`images.unoptimized: true`）。 |
| `next-env.d.ts` | Next.js 自動產生的 TypeScript 型別宣告檔。 |
| `tsconfig.json` | TypeScript 編譯設定與 `@/*` 路徑別名定義。 |
| `postcss.config.mjs` | PostCSS 組態檔，設定 Tailwind CSS v4 編譯外掛。 |
| `Dockerfile` | GCP Cloud Run Job 容器映像檔定義（Python 3.12 + `git` + `unar`），打包 `scripts/` 同步、佇列與法遵檢查腳本及 `src/data/cases/`。 |
| `.gitignore` | Git 忽略清單，排除 `node_modules/`、`.next/`、`out/`、`.env*`、`scripts/sync.log` 與各類憑證 JSON 檔。 |

### 2. GitHub Actions 工作流程（`.github/workflows/`）

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `.github/workflows/deploy.yml` | 推送至 `main` 時建置 Next.js 靜態網站並部署至 GitHub Pages，結束後自動清理舊紀錄僅保留最近 5 筆。 |
| `.github/workflows/deploy-gas.yml` | 當 `gas/**` 異動推上 `main` 時，透過 `@google/clasp` 自動推送並原地更新同一個 GAS Web App 部署。 |
| `.github/workflows/process-queue.yml` | 每 2 小時自動執行（或手動指定 `jid`），執行 `scripts/process_gdrive_queue.py` 解析待處理案件並提交更新。 |
| `.github/workflows/check-jdoc-public.yml` | 每日臺灣時間 `00:30`（`16:30 UTC`）透過 WIF 觸發 GCP `lexcite-jdoc-check`，唯讀檢查站內案件與引用是否仍公開。 |
| `.github/workflows/sync-opendata-gdrive.yml` | 手動或台灣自架 Runner 備用的 OpenData 月包同步至 Google Drive 工作流程（無排程）。 |
| `.github/workflows/gdrive-inventory.yml` | 手動觸發之唯讀 Google Drive 容量盤點工作流程，執行 `scripts/gdrive_inventory.py` 產出年份分布與 BigQuery 費用推估報表。 |
| `.github/workflows/build-jid-index.yml` | 手動觸發之增量年度 JID 索引建置與引用連結回填工作流程，掃描 `.rar` 檔名建立輕量索引並自動更新 `src/data/cases/*.json` 精準直連網址。 |

### 3. 前端頁面與元件（`src/`）

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `src/app/layout.tsx` | 全站根版面配置，包含頁首導覽列、頁尾聲明與全站 `noindex, nofollow` 搜尋引擎阻擋設定。 |
| `src/app/globals.css` | 全域樣式設定，匯入 Tailwind CSS 與 `@xyflow/react` 樣式。 |
| `src/app/page.tsx` | 首頁伺服器元件，讀取全部案件 JSON 並傳入 `CaseDirectory`，同時顯示最近部署時間（台灣時間）。 |
| `src/app/cases/[slug]/page.tsx` | 個別案件專頁，依序呈現基本資訊與統計卡、分類判決字號圖卡、三層階層圖譜、爭點／論點雙欄及判決理由與截圖。 |
| `src/components/CaseDirectory.tsx` | 首頁案件目錄與搜尋篩選元件，含司法院網址白名單驗證、送出待解析判決至 GAS/GitHub 及「Google Drive 待解析佇列」即時面板。 |
| `src/components/CitationGraph.tsx` | 基於 `@xyflow/react` 的三層互動式引用階層圖譜（本案判決 → 論點＋法條 → 引用判決），支援依立場篩選節點。 |
| `src/components/CitationModal.tsx` | 引用細節彈出視窗，顯示立場與第二標示徽章、案號、判決日期、引用重點、對應爭點與論點、事實核對／省略說明、原文段落、劃記截圖與司法院閱讀連結。 |
| `src/components/HighlightImageThumb.tsx` | 判決書劃記截圖縮圖元件，處理 `withBasePath` 路徑前綴並提供 Lightbox 點擊放大檢視。 |
| `src/components/StanceBadge.tsx` | 立場徽章元件，定義 `STANCE_META`（`aligned`、`partial`、`indirect_lower`、`lower_affirmed`、`not_found`、`unverified`）、`FACT_SUPPORT_META` 與方案 B 第二標示。 |
| `src/lib/cases.ts` | 伺服器端案件資料讀取工具（`getAllCases`、`getCaseBySlug`），從 `src/data/cases/*.json` 載入並依判決日期排序。 |
| `src/types/judgment.ts` | 全站核心 TypeScript 型別定義（`StanceType`、`CitationType`、`FactSupportType`、`FidelityType`、`AttributionType`、`CitedJudgment`、`JudgmentCase` 等）。 |

### 4. 案件資料與公開靜態資源（`src/data/cases/`、`public/`）

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `src/data/cases/TNHV-113-上-127-20260210-1.json` | 臺灣高等法院臺南分院 113 年度上字第 127 號民事判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPDM-114-訴-51-20260416-2.json` | 臺灣臺北地方法院 114 年度訴字第 51 號刑事判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPDM-115-審簡-1959-20261130-1.json` | 臺灣臺北地方法院 115 年度審簡字第 1959 號刑事簡易判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPHM-114-國審上重訴-4-20260127-6.json` | 臺灣高等法院 114 年度國審上重訴字第 4 號刑事判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPHV-114-重上-117-20260929-2.json` | 臺灣高等法院 114 年度重上字第 117 號民事判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPHV-114-重上-286-20261103-1.json` | 臺灣高等法院 114 年度重上字第 286 號民事判決之結構化解析與引用核對資料。 |
| `src/data/cases/TPSV-115-台上-1001-20260902-1.json` | 最高法院 115 年度台上字第 1001 號民事裁定之結構化解析與引用核對資料。 |
| `public/robots.txt` | 搜尋引擎爬蟲阻擋設定（`User-agent: *`、`Disallow: /`）。 |
| `public/screenshots/TNHV-113-上-127-20260210-1/*.png` | 臺南高分院 113 年度上字第 127 號之 PyMuPDF 去識別化劃記截圖（13 張）。 |
| `public/screenshots/TPDM-114-訴-51-20260416-2/*.png` | 臺北地院 114 年度訴字第 51 號之 PyMuPDF 去識別化劃記截圖（9 張）。 |
| `public/screenshots/TPDM-115-審簡-1959-20261130-1/*.png` | 臺北地院 115 年度審簡字第 1959 號之 PyMuPDF 去識別化劃記截圖（8 張）。 |
| `public/screenshots/TPHM-114-國審上重訴-4-20260127-6/*.png` | 臺灣高院 114 年度國審上重訴字第 4 號之 PyMuPDF 去識別化劃記截圖（9 張）。 |
| `public/screenshots/TPHV-114-重上-117-20260929-2/*.png` | 臺灣高院 114 年度重上字第 117 號之 PyMuPDF 去識別化劃記截圖（23 張）。 |
| `public/screenshots/TPHV-114-重上-286-20261103-1/*.png` | 臺灣高院 114 年度重上字第 286 號之 PyMuPDF 去識別化劃記截圖（10 張）。 |
| `public/screenshots/TPSV-115-台上-1001-20260902-1/*.png` | 最高法院 115 年度台上字第 1001 號之 PyMuPDF 去識別化劃記截圖（4 張）。 |

### 5. Google Apps Script 佇列服務（`gas/`）

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `gas/Code.gs` | GAS Web App 主程式，提供 `doGet` / `doPost` 讀寫 Google Drive `pending_queue.json`，具 `LockService` 併發鎖、網址／`JID` 驗證、去重與 `ADMIN_KEY` 狀態更新保護。 |
| `gas/appsscript.json` | GAS 專案組態檔，設定 `Asia/Taipei` 時區、V8 執行環境與匿名可存取之 Web App 權限。 |

### 6. Python 資料同步、解析、核對與截圖腳本（`scripts/`）

| 檔案路徑 | 功能說明 |
| :--- | :--- |
| `scripts/opendata_sync.py` | 司法院 OpenData 裁判書 `.rar` 月包同步工具，支援上傳至 Google Drive（8 MB 分塊續傳）、`--list`、`--auth`、`--download-dir`、`--verify-dir`（三層完整性核對）與 `--upload-dir`（本機補傳）。 |
| `scripts/process_gdrive_queue.py` | 第一階段佇列處理腳本，從 GAS 讀取待處理案件、自 Google Drive 抓取月份 `.rar` 並以 `lsar`/`unar` 擷取單筆 JSON（或退回夜間 `/JDoc` API），產生圖譜並更新 GAS 狀態。 |
| `scripts/fetch_and_parse.py` | 司法院夜間單筆 API（`/Auth`、`/JDoc`）抓取器與規則式判決解析器，負責案號抽取、立場分類、爭點論點切分，並於有 `JFULLPDF` 時產製截圖。 |
| `scripts/verify_citations.py` | 引用核對引擎，實作 `Citation_Verify_Rules.md` 步驟 0（`citationType`）、步驟 1～5（見解引文逐字與歸屬核對）及步驟 F（事實援引與罪名／主文結果核對）。 |
| `scripts/highlight_pdf.py` | PyMuPDF（`fitz`）與 Pillow PDF 劃記截圖工具，依字元座標定位多行中文段落、繪製螢光筆／邊條／底線／理由編號圓圈、自動去識別化遮罩並支援跨頁拼接。 |
| `scripts/cloudrun_queue.py` | GCP Cloud Run（`asia-east1`）夜間排程進入點，檢查 GAS 佇列、淺層 clone 儲存庫、執行 `process_gdrive_queue.main()` 並推回產出檔案至 `main`。 |
| `scripts/gdrive_queue.py` | 本機命令列工具，用於直接讀取或手動更新 Google Drive 中的 `pending_queue.json`（`list`、`mark-done`、`mark-failed`）。 |
| `scripts/gdrive_inventory.py` | 唯讀 Google Drive 容量盤點腳本，統計壓縮月包總數、年份容量與缺漏月份，並推估 BigQuery 儲存月費。 |
| `scripts/build_jid_index.py` | 增量年度 JID 索引建置腳本，以 `lsar` 讀取 `.rar` 內部檔名（不解壓）產出按民國年分檔之 `<year>.txt.gz`，支援 Google Drive `jid_index/` 與 GitHub Release 自動備援。 |
| `scripts/resolve_citation_urls.py` | 引用判決連結解析器，依站內案件與輕量年度 JID 索引自動回填各引用判決之精準 `fjudId`、`fjudUrl`（`data.aspx?ty=JD&id=...`）、`rocDate` 與 `localSlug`。 |
| `scripts/process_deletions.py` | 移除與不公開裁判法遵處理器，支援 `JDoc`「查無資料」與 `Delete-Infor` 解析、他案引用去連結與摘錄遮蔽、`jid_index` 刪除、`deletion_log` 寫入及夜間 `--check-cases` 唯讀檢查。 |
| `scripts/build_parquet.py` | 本機 DuckDB + Parquet 兩段式轉檔腳本（支援 `LEXCITE_ARCHIVE_DIR`／`LEXCITE_PARQUET_DIR`、ZSTD 壓縮、Hive 分區、跨版本隔離與 `--verify` 去重驗證）。 |
| `scripts/tests/` | Python 單元測試套件（`test_verify_citations.py`、`test_process_deletions.py`、`test_build_parquet.py`）。 |
| `scripts/requirements.txt` | Python 腳本相依套件清單（`google-api-python-client`、`google-auth`、`pymupdf`、`pillow`）。 |
| `scripts/run_opendata_sync.bat` | Windows 工作排程器用批次檔，設定 UTF-8 編碼後執行 `opendata_sync.py` 並將輸出寫入 `scripts/sync.log`。 |

