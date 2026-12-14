# LexCite GitHub 觸發 GCP Cloud Run 自動化部署規劃

本文件整理透過 GitHub 觸發 **GCP（`asia-east1` 台灣彰化機房）** 自動化建置與部署 Cloud Run Jobs 的架構討論、方案比較與權限設計，供後續實作參考。

---

## 一、現行架構與自動化需求

目前 LexCite 在 GCP 端部署了共用同一個 `Dockerfile` 的 Cloud Run Jobs：
1. **`lexcite-opendata-sync`**：使用預設 `CMD ["python3", "opendata_sync.py"]`，由 Cloud Scheduler 每月 20 日 04:00 執行。
2. **`lexcite-night-queue`**：覆寫 `--command python3 --args cloudrun_queue.py`，由 Cloud Scheduler 每日凌晨 02:00 執行。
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
