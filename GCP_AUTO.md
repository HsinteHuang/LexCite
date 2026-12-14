# LexCite GitHub 觸發 GCP Cloud Run 自動化部署規劃

本文件整理透過 GitHub 觸發 **GCP（`asia-east1` 台灣彰化機房）** 自動化建置與部署 Cloud Run Jobs 的架構討論、方案比較與權限設計，供後續實作參考。

---

## 一、現行架構與自動化需求

目前 LexCite 在 GCP 端部署了共用同一個 `Dockerfile` 的 Cloud Run Jobs：
1. **`lexcite-opendata-sync`**：使用預設 `CMD ["python3", "opendata_sync.py"]`，由 Cloud Scheduler 每月 20 日 04:00 執行。
2. **`lexcite-night-queue`**：覆寫 `--command python3 --args cloudrun_queue.py`，由 Cloud Scheduler 每日凌晨 02:00 執行。
4. **`lexcite-daily-sync`**（第 17 項，2026-12-14 新增）：覆寫 `--command python3 --args -B,daily_sync.py`，由 Cloud Scheduler（`35 0 * * *`，`Asia/Taipei`）每日觸發，抓 `JList`＋`JDoc` 寫入 Drive `LexCite/sync/`。設定步驟見第七節。
3. **`lexcite-jdoc-check`**：覆寫 `--command python3 --args -B,scripts/process_deletions.py,--check-cases`，由 **Cloud Scheduler（`30 0 * * *`，`Asia/Taipei`）** 每日凌晨 00:30 準時觸發（亦保留 `.github/workflows/check-jdoc-public.yml` 供手動觸發），檢查站內案件與引用是否仍公開（完整報告僅留存於 GCP Cloud Run 私有日誌，不印出於公開 Actions log）。

當 `Dockerfile`、`scripts/requirements.txt` 或 `scripts/*.py` 異動時，過去需手動進入 Cloud Shell 執行 `gcloud run jobs deploy --source .`，並在更新後手動清理 Artifact Registry 舊 digest 以維持在每月 **0.5 GB 免費額度**內。透過 GitHub 觸發自動化部署，即可比照 `.github/workflows/deploy-gas.yml` 的體驗，推送程式碼後自動完成映像檔更新與清理。

---

## 二、方案比較：GitHub Actions 主動部署 vs. GCP Cloud Build 觸發

| 比較項目 | 方案一：GitHub Actions 主動部署（**推薦**） | 方案二：GCP Cloud Build Trigger |
| :--- | :--- | :--- |
| **觸發方式** | 新增 `.github/workflows/deploy-cloudrun.yml`，監聽 `main` 的 `Dockerfile` 與 `scripts/**` 異動（並支援 `workflow_dispatch` 手動觸發） | 於 GCP Console 連結 GitHub App，設定 `cloudbuild.yaml` 與路徑過濾條件 |
| **建置資源與費用** | 在 **GitHub Actions 免費 Runner** 執行 `docker build` → 直接 `docker push` 至 Artifact Registry，**不耗用 GCP Cloud Build** | 每次建置皆啟動 GCP Cloud Build（雖有每日免費額度，但仍受 GCP 配額與帳單控管） |
| **雙 Job 同步更新** | 僅建置 **1 份映像檔**，一次 `gcloud run jobs update` 同時更新兩個 Job | 可於 `cloudbuild.yaml` 依序更新兩個 Job |
| **舊映像檔自動清理** | 可在 workflow 最後一步自動刪除未使用的舊 digest，**自動守住 0.5 GB 免費額度** | 需額外撰寫清理步驟或設定 Artifact Registry Cleanup Policy |
| **監控與管理體驗** | Pages / GAS / 佇列 / Cloud Run 全部集中在 GitHub Actions 檢視與一鍵重跑 | 部署紀錄分散於 GCP Console |
| **驗證設定** | 需設定 **Workload Identity Federation（OIDC 免金鑰，官方最推薦）** 或部署用 Service Account JSON | 直接透過 GitHub App 授權，免於 GitHub 端存放金鑰 |

---

## 三、為什麼方案一（GitHub Actions）最適合 LexCite？

1. **精準路徑過濾，平常更新網站零觸發**
   * 設定 `paths: ["Dockerfile", "scripts/**"]`（可排除本機專用檔如 `scripts/run_opendata_sync.bat`、`scripts/gdrive_queue.py`）：平常推送前端 `src/`、新增案件 JSON（`src/data/cases/`）、截圖（`public/screenshots/`）或更新文件時**完全不會觸發**，僅在 Python 腳本、套件清單或 `Dockerfile` 有異動時才重建。
2. **單次建置，安全原地更新雙 Job**
   * `lexcite-opendata-sync` 與 `lexcite-night-queue` 共用同一份容器映像檔，只差在啟動指令與參數。
   * 使用 `gcloud run jobs update <job> --image <新映像檔>` 僅替換映像檔版本，**不會覆蓋**既有綁定的 Secret Manager（如 `OPENDATA_USER`、`GDRIVE_OAUTH_JSON`、`GH_PUSH_TOKEN` 及未來新增的 `GEMINI_API_KEY`）、環境變數、`--command`/`--args` 與 Cloud Scheduler 排程。
3. **自動化清理 Artifact Registry 舊映像檔**
   * 部署成功後自動清除沒有被任何 Job 參照的舊版本 digest，省去每次手動進 Cloud Shell 檢查與刪除的步驟，長期將儲存空間維持在每月 0.5 GB 免費額度內。
4. **沿用全專案工作流程慣例**
   * 支援 `workflow_dispatch` 手動觸發，並於每次執行結束後自動刪除較舊 workflow 紀錄，**僅保留最近 5 筆已完成紀錄**。

---

## 四、方案一的最小權限與認證設計

### 1. 專屬部署 Service Account 最小權限（Least Privilege）
建議於 GCP 專案 `lexcite` 建立專供部署使用的服務帳戶（例如 `github-deployer@lexcite.iam.gserviceaccount.com`），僅賦予以下 **3 個 IAM 角色**：

| IAM 角色 | 用途說明 |
| :--- | :--- |
| `roles/artifactregistry.repoAdmin` | 推送新容器映像檔至 Artifact Registry，並刪除未使用的舊 digest（若不自動清理舊檔，僅需 `roles/artifactregistry.writer`） |
| `roles/run.developer` | 更新 `lexcite-opendata-sync` 與 `lexcite-night-queue` 兩個 Cloud Run Jobs 的映像檔 |
| `roles/iam.serviceAccountUser` | 允許部署流程沿用 Cloud Run Job 既有的執行服務帳戶（`<PROJECT_NUMBER>-compute@developer.gserviceaccount.com`） |

### 2. 認證方式選擇

| 認證方式 | 優點 | 缺點／注意事項 |
| :--- | :--- | :--- |
| **Workload Identity Federation（WIF / OIDC）**<br>*(官方強烈推薦)* | GitHub Actions 執行時動態換發短期權杖，**GitHub Secrets 內不需存放任何長期 JSON 私鑰**，零外洩與輪替風險 | 初次需於 Cloud Shell 執行一次 Pool / Provider 綁定指令 |
| **Service Account JSON Key** | 建立金鑰後直接貼入 GitHub Secret 即可使用，設定步驟最少 | 屬於長期靜態私鑰，安全性較低，需妥善保管與定期輪替 |

---

## 五、後續實作待確認項目

開始撰寫 workflow 與部署腳本前，可確認以下項目：
1. **選定方案**：方案一（GitHub Actions + WIF 免金鑰）、方案一（GitHub Actions + SA JSON），或方案二（GCP Cloud Build）。
2. **實作交付物**（選定方案一後）：
   * 新增 `.github/workflows/deploy-cloudrun.yml`（含路徑過濾、單次 `docker build`/`push`、更新雙 Cloud Run Jobs、清理舊映像檔 digest 及保留近 5 筆執行紀錄）。
   * 整理可於 Cloud Shell 一鍵執行的 GCP IAM / WIF 初始化指令，並將新檔案與 Secrets 補登至 `README.md`。

---

## 六、`lexcite-jdoc-check` 與 WIF 一次性 Cloud Shell 設定指令

> 以下指令請由**專案擁有者於 GCP Cloud Shell 執行一次**（請先替換 `PROJECT_ID` 與 `REPO` 為實際值）：

```bash
export PROJECT_ID="lexcite"
export REGION="asia-east1"
export REPO="HsinteHuang/LexCite"
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")

# 1. 建立供 GitHub Actions 使用的服務帳戶（最小權限：僅執行 Cloud Run Jobs）
gcloud iam service-accounts create github-jdoc-runner \
  --project="$PROJECT_ID" \
  --display-name="GitHub Actions JDoc Check Runner"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:github-jdoc-runner@${PROJECT_ID}.iam.gserviceaccount.com" \
  --role="roles/run.developer"

# 2. 建立 Workload Identity Pool 與 GitHub OIDC Provider（若已存在可跳過建立）
gcloud iam workload-identity-pools create github-pool \
  --project="$PROJECT_ID" \
  --location="global" \
  --display-name="GitHub Actions Pool"

gcloud iam workload-identity-pools providers create-oidc github-provider \
  --project="$PROJECT_ID" \
  --location="global" \
  --workload-identity-pool="github-pool" \
  --display-name="GitHub OIDC Provider" \
  --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository == '${REPO}'" \
  --issuer-uri="https://token.actions.githubusercontent.com"

# 3. 綁定此 GitHub Repo 允許模擬 github-jdoc-runner
gcloud iam service-accounts add-iam-policy-binding \
  "github-jdoc-runner@${PROJECT_ID}.iam.gserviceaccount.com" \
  --project="$PROJECT_ID" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github-pool/attribute.repository/${REPO}"

# 4. 印出需填入 GitHub Repository Variables 的兩個值（GCP_WIF_PROVIDER / GCP_WIF_SERVICE_ACCOUNT）
echo "GCP_WIF_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github-pool/providers/github-provider"
echo "GCP_WIF_SERVICE_ACCOUNT=github-jdoc-runner@${PROJECT_ID}.iam.gserviceaccount.com"

# 5. 建立 Cloud Run Job（於 repo 根目錄執行，沿用 Dockerfile 與 Secret Manager 帳密）
gcloud run jobs deploy lexcite-jdoc-check \
  --project="$PROJECT_ID" \
  --region="$REGION" \
  --source=. \
  --command="python3" \
  --args="-B,scripts/process_deletions.py,--check-cases" \
  --set-secrets="OPENDATA_USER=OPENDATA_USER:latest,OPENDATA_PWD=OPENDATA_PWD:latest" \
  --max-retries=0 \
  --task-timeout=15m
```

---

## 七、`lexcite-daily-sync`（每日增量同步）與失敗告警：一次性 Cloud Shell 設定

依據 `Daily_Sync_Design.md` 與 `worknote.md` 第 17、18 項。請在 Cloud Shell 依序執行；`<...>` 為需替換的值，**不要把帳密或 Email 寫進 repo**。

```bash
PROJECT_ID=lexcite
REGION=asia-east1
IMAGE=asia-east1-docker.pkg.dev/lexcite/cloud-run-source-deploy/lexcite-jdoc-check:latest

# 0. 查現有設定，沿用同樣的 Secret 名稱與排程服務帳戶
gcloud run jobs describe lexcite-opendata-sync --region="$REGION" --format="yaml(spec.template.spec.template.spec.containers[0].env)"
gcloud scheduler jobs list --location="$REGION"
gcloud scheduler jobs describe <lexcite-jdoc-check 的排程名稱> --location="$REGION" --format="value(httpTarget.oauthToken.serviceAccountEmail)"

# 1. 建立 Job（沿用共用映像；帳密與 Drive 憑證來自 Secret Manager）
gcloud run jobs create lexcite-daily-sync \
  --project="$PROJECT_ID" --region="$REGION" --image="$IMAGE" \
  --command="python3" --args="-B,daily_sync.py" \
  --set-secrets="OPENDATA_USER=OPENDATA_USER:latest,OPENDATA_PWD=OPENDATA_PWD:latest,GDRIVE_OAUTH_JSON=GDRIVE_OAUTH_JSON:latest" \
  --set-env-vars="GDRIVE_FOLDER_ID=<與 lexcite-opendata-sync 相同的值>" \
  --max-retries=0 --task-timeout=6h --memory=1Gi
#   若 GDRIVE_FOLDER_ID 在 lexcite-opendata-sync 是以 Secret 綁定，改放進 --set-secrets。

# 2. 試跑（00:00～06:00 之間；只抓 20 筆，其餘留在 pending）
gcloud run jobs execute lexcite-daily-sync --region="$REGION" --args="-B,daily_sync.py,--limit,20" --wait

# 3. 排程：每日 00:35（與 00:30 的 lexcite-jdoc-check 錯開）
gcloud scheduler jobs create http lexcite-daily-sync-trigger \
  --location="$REGION" --schedule="35 0 * * *" --time-zone="Asia/Taipei" \
  --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT_ID}/jobs/lexcite-daily-sync:run" \
  --http-method=POST \
  --oauth-service-account-email="<步驟 0 查到的排程服務帳戶>"
```

* **試跑 3 晚**（第 17 項驗收）：步驟 3 先不做，或建立後 `gcloud scheduler jobs pause lexcite-daily-sync-trigger`；三晚手動執行並回報 `SYNC_SUMMARY` 與 Drive `sync/` 下的檔名、大小，經使用者確認後再啟用排程。
* **結束代碼**：`0` 全部完成；`1` Auth／JList 失敗；`2` JList 無資料；`3` 有 JID 留待隔晚（05:50 截止或 JDoc 錯誤）或連續 3 晚失敗而放棄（`sync_log` 列出 JID）。非 0 時 Cloud Run 將該次執行記為失敗，觸發下方告警。

### 失敗告警（第 18 項，Email 通知）

```bash
# 4. 建立 Email 通知管道（Email 只在指令中輸入，不寫進 repo）
gcloud beta monitoring channels create --display-name="LexCite 告警" --type=email \
  --channel-labels=email_address=<你的 Email>
gcloud beta monitoring channels list --format="value(name,displayName)"   # 記下 projects/.../notificationChannels/<ID>

# 5. 告警政策：lexcite-daily-sync 或 lexcite-jdoc-check 任一次執行失敗即通知
cat > /tmp/lexcite-job-failed.json <<'JSON'
{
  "displayName": "LexCite Cloud Run Job 執行失敗",
  "combiner": "OR",
  "conditions": [{
    "displayName": "failed execution",
    "conditionThreshold": {
      "filter": "resource.type = \"cloud_run_job\" AND metric.type = \"run.googleapis.com/job/completed_execution_count\" AND metric.labels.result = \"failed\" AND resource.labels.job_name = monitoring.regex.full_match(\"lexcite-(daily-sync|jdoc-check)\")",
      "aggregations": [{"alignmentPeriod": "300s", "perSeriesAligner": "ALIGN_SUM"}],
      "comparison": "COMPARISON_GT",
      "thresholdValue": 0,
      "duration": "0s"
    }
  }],
  "alertStrategy": {"autoClose": "86400s"},
  "documentation": {"content": "查看 Cloud Run 執行紀錄的 SYNC_SUMMARY／SUMMARY 列，以及 Drive LexCite/sync/sync_log/。", "mimeType": "text/markdown"}
}
JSON
gcloud alpha monitoring policies create --policy-from-file=/tmp/lexcite-job-failed.json \
  --notification-channels="projects/${PROJECT_ID}/notificationChannels/<ID>"
```

* **連續 2 晚未成功**：每晚失敗都會各寄一封，連續兩封即代表連續兩晚未成功。**排程本身沒有觸發**（沒有任何執行紀錄）時上述政策不會發信，請在 Console「Monitoring → 快訊」另建一個「`completed_execution_count`（`job_name = lexcite-daily-sync`）資料缺漏」條件，期間設為可設定的最大值（至少 24 小時）。
* **驗收**（第 18 項）：以錯誤帳密執行一次（例如暫時改用另一個 Secret 版本），確認收到 Email，回報截圖。

