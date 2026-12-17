# LexCite 專案開發與案件處理規範（AGENTS.md）

本文件為所有 AI 開發助理與協作者處理 LexCite 案件資料、PyMuPDF 截圖與自動化腳本時**必須遵守**的強制規範。

---

## 一、案件第二階段深度複核強制清單

處理任何 `graphed` 或新增案件（`src/data/cases/<slug>.json`）時，務必依序確認以下項目：

1. **個資與法人名稱去識別化（絕對強制）**
   * **範圍**：所有**自然人**（當事人、承受訴訟／繼承人、證人、律師、關係人）與**法人**（銀行、公司、事務所、基金會、協會等）名稱，以及身分證號、帳號、門牌等資訊。
   * **不遮罩**：法官、檢察官、書記官等依職務列名之公務員姓名不必遮罩（判決本即公開列名；2026-12-17 使用者決定）。
   * **JSON 文字**：`overview`、`issues`、`arguments`、`reasoning`、`citations[].summary`、`citations[].occurrences[].excerpt` 內不得留存未遮罩的自然人或法人全名，一律遮罩中間字元為 `○`（如 `李○輝`、`中○○○○○行`）。
   * **PyMuPDF 截圖**：一律使用 [`scripts/highlight_pdf.py`](scripts/highlight_pdf.py)。該腳本於 `redact_names=None` 時已預設自動呼叫 `extract_redact_names_from_doc(doc)` 抽取並遮罩；若判決內文出現簡稱或未自動抓到的銀行／公司／證人名稱，**必須額外傳入 `redact_names=[...]` 補充合併遮罩**，產圖後並應抽樣開圖確認無漏遮。
2. **判決理由出處限定**
   * `reasoning` 區塊內容嚴格限定為判決書「**得心證之理由**」（刑事一審則對應實體認定理由），不可將「程序方面」、「當事人主張」或「不爭執事項」混入 `reasoning`。
3. **法院與立場校對**
   * 須核對「原法院」所指之實際一審法院（不可誤植為二審法院名稱）。
   * 依 [`README.md`](README.md) 第三節準則複核立場：見解相符（`aligned`）、部分支持（`partial`，含原審一部維持一部廢棄）、原審見解（`indirect_lower`）。
4. **原始 PDF 不入庫**
   * 司法院原始 PDF 僅可暫存於系統暫存目錄或工作區外，**嚴禁提交至 Git Repo**。

---

## 二、資料架構與自動化約定

* **DuckDB + Parquet 規劃**：請參閱 [`DuckDB_table.md`](DuckDB_table.md)，其中分區鍵 `extractor_version`、`pkg_year`、`pkg_month` 僅存於 Hive 分區路徑，不重複寫入 Parquet 檔案欄位。
* **GAS 佇列自動結案**：push 至 `main` 觸發 `.github/workflows/deploy.yml` 完成 GitHub Pages 部署後，會自動檢查 `public/screenshots/<slug>/*.png` 並將對應的 `graphed` 案件標記為 `done`。
