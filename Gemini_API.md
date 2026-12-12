# LexCite 串接 Google Gemini API 申請與設定指南

本文件整理 **LexCite** 專案串接 Google Gemini API 的架構安全原則、金鑰申請流程、各執行環境設定方式、官方 Python SDK 測試範例與模型選用建議。

---

## 一、架構安全原則（LexCite 專屬）

> [!CAUTION]
> LexCite 前端採用 Next.js 純靜態匯出（`output: "export"`）並部署於 GitHub Pages，**嚴禁將 `GEMINI_API_KEY` 寫入前端程式碼或 `NEXT_PUBLIC_*` 環境變數**，否則會直接暴露於公開原始碼與瀏覽器中。

正確的呼叫位置應限定於後端或背景自動化腳本：
* **自動化解析管線（推薦）**：在 `scripts/fetch_and_parse.py` 或 `scripts/process_gdrive_queue.py` 中呼叫 Gemini API（由 GitHub Actions 或 GCP Cloud Run Job `lexcite-night-queue` 執行），將原本的規則式解析升級為 AI 語意分析（精準判定立場 `aligned` / `partial` / `indirect_lower`、整理爭點／論點與「得心證之理由」）。
* **若未來需要網頁端即時互動**：應透過受控的雲端後端代理（例如 GCP Cloud Run Service 或 GAS Web App）代為呼叫，金鑰僅保存於伺服器端。

---

## 二、步驟一：在 Google AI Studio 申請 Gemini API Key

1. 前往 [Google AI Studio API Keys](https://aistudio.google.com/api-keys) 並以 Google 帳號登入。
2. 點擊 **Create API key**，依需求選擇 Google Cloud 專案：
   * **方案 A（免費層／初期測試）**：讓 AI Studio 自動建立新專案與金鑰。免費層具每分鐘／每日請求上限，適合開發測試（請留意免費層資料使用條款）。
   * **方案 B（串接現有 `lexcite` GCP 專案，正式運作推薦）**：
     * 因 LexCite 已建立 GCP 專案 `lexcite` 並連結帳單，可於 AI Studio 選擇 **Import existing Google Cloud project** 匯入該專案後再建立金鑰（或於 API Keys 頁面點擊 **Set up billing** 啟用計費）。
     * **優點**：速率限制（Rate Limit）較高、帳單與現有 Cloud Run 統一管理，且付費層級（Paid Tier）之 API 請求內容不會用於模型訓練。
3. **確認金鑰權限限制**：
   * 自 2026 年 5 月起，AI Studio 新建的金鑰預設為僅限 Gemini API 使用的受限 Auth Key；未設定限制的舊式標準金鑰會被 Gemini API 拒絕。
   * 若既有金鑰旁顯示 `Unrestricted`，請移至該標籤上點擊 **Add restrictions → Restrict to Gemini API only** 並確認儲存。
4. 複製產生的 API Key 並妥善保管，**嚴禁寫入程式碼或提交至 Git 儲存庫**。

---

## 三、步驟二：設定費用監控與預算警報

若使用已連結帳單的 GCP `lexcite` 專案，建議同步開啟用量監控與預算快訊：
1. 於 Google AI Studio 左側選單 **Usage & Billing** 即時檢視每日 Token 用量與預估費用。
2. 前往 [GCP 帳單預算與快訊](https://console.cloud.google.com/billing/budgets) 建立或調整整專案每月預算提醒（例如 NT\$100～NT\$300，於 50% / 90% / 100% 寄送 Email 通知）。

---

## 四、步驟三：在各執行環境設定 `GEMINI_API_KEY`

環境變數名稱統一採用官方預設的 **`GEMINI_API_KEY`**。

### 1. 本機開發測試
* **Windows PowerShell**：
  ```powershell
  $env:GEMINI_API_KEY = "貼上你的_API_KEY"
  ```
* **Linux / macOS**：
  ```bash
  export GEMINI_API_KEY="貼上你的_API_KEY"
  ```
* 若寫入 `.env.local` 或 `scripts/.env.sync`，請確認檔案已被 `.gitignore` 忽略，切勿納入版控。

### 2. GitHub Actions（`.github/workflows/process-queue.yml`）
1. 前往 GitHub 儲存庫：`Settings → Secrets and variables → Actions`。
2. 切換至 **Secrets** 分頁，點選 **New repository secret**：
   * **Name**：`GEMINI_API_KEY`
   * **Secret**：貼上你的 API Key → 儲存。
3. 在 `.github/workflows/process-queue.yml` 的 `Process Google Drive pending queue` 步驟 `env:` 區塊中加入：
   ```yaml
   GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
   ```

### 3. GCP Cloud Run Job（夜間排程 `lexcite-night-queue`）
1. 前往 GCP Console → **Secret Manager → 建立密鑰**：
   * 名稱輸入 `GEMINI_API_KEY`，密鑰值貼上 API Key。
   * *(Cloud Run 預設服務帳戶先前已賦予 `roles/secretmanager.secretAccessor`，無需重複開權限。)*
2. 於 Cloud Shell 執行指令掛載此 Secret：
   ```bash
   gcloud run jobs update lexcite-night-queue \
     --region asia-east1 \
     --update-secrets GEMINI_API_KEY=GEMINI_API_KEY:latest
   ```

---

## 五、步驟四：安裝官方 Python SDK 與測試連線

請使用 Google 官方統一維護的新版 SDK **`google-genai`**（請勿使用已淘汰的舊套件 `google-generativeai`）。

### 1. 新增相依套件
在 `scripts/requirements.txt` 補上一行：
```text
google-genai
```

本機安裝：
```bash
pip install -r scripts/requirements.txt
```

> [!NOTE]
> 若 Cloud Run Job 也要使用 Gemini API，更新 `scripts/requirements.txt` 與 Python 腳本後，需重新執行 `gcloud run jobs deploy --source .` 以重建 `Dockerfile` 容器映像檔。

### 2. Python 連線測試範例
`genai.Client()` 會自動讀取環境變數 `GEMINI_API_KEY`：

```python
from google import genai

client = genai.Client()
interaction = client.interactions.create(
    model="gemini-3.8-flash",
    input="請用一句話說明台灣民事判決書中『得心證之理由』的作用。",
)
print(interaction.outputs[-1].text)
```

> [!TIP]
> 整合至 LexCite 解析管線時，建議搭配 SDK 的 **Structured Output（JSON Schema）**，直接鎖定輸出格式符合 `src/types/judgment.ts` 所定義的案件 JSON 結構，避免解析格式漂移。

### 3. 模型選用參考
最新模型清單、Context 上限與定價請以 [Google AI Studio Models 官方文件](https://aistudio.google.com/docs/models) 為準：
* **低成本快速批次解析**：`gemini-3.5-flash-lite`、`gemini-3.8-flash`（速度快、單價低，適合大量初版解析與摘要）。
* **深度法律語意分析**：`gemini-4-hydrogen`（支援 1M context 與推理，適合長篇判決書的引用立場精準判定、區分見解相符／部分支持／原審見解，亦支援直接讀取原始 PDF 進行多模態分析）。

---

## 六、補充：Google AI Studio 與 GCP Vertex AI 比較

| 比較項目 | Google AI Studio（Gemini Developer API） | GCP Vertex AI |
| :--- | :--- | :--- |
| **驗證方式** | `GEMINI_API_KEY` | GCP Service Account IAM（免靜態 API Key） |
| **跨平台相容** | 本機、GitHub Actions、Cloud Run 皆可直接共用同一組金鑰 | 最適合純 GCP 內部服務（如 Cloud Run） |
| **導入難度** | 最低（推薦優先採用） | 中（需額外設定 Vertex AI API 與 IAM 權限） |
| **SDK 遷移成本** | 使用 `google-genai` 套件 | 同樣使用 `google-genai`（切換 `vertexai=True` 即可無痛移轉） |

---

## 七、金鑰對照補充

| 名稱 | 產生來源 | 存放位置 | 用途 |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY` | Google AI Studio (`aistudio.google.com/api-keys`) | GitHub Secrets / GCP Secret Manager / 本機環境變數 | 提供背景解析腳本呼叫 Gemini API 進行判決語意解析與立場分類 |
