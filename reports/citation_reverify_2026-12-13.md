# LexCite 既有 7 件案件引用重新核對差異報告（2026-12-13 修訂版）

依據修訂後 `Citation_Verify_Rules.md`（方案 B 與規則 4-6 勘誤）及 `scripts/verify_citations.py` 重新核對 `src/data/cases/*.json` 全部 7 件案件之引用結果（僅產出差異報告，待確認後再寫回其餘 6 件 JSON；`TNHV-113-上-127-20260210-1.json` 已於項目 9 以程式實跑結果更新）。

- **基準舊值來源**：全面改採第二批開始前 commit `097ad85` 之各案件 JSON `primaryStance`。
- **站內已收錄案件先前誤判 `not_found` 之原因釐清**：`src/data/cases/*.json` 僅存摘要欄位（`overview`、`arguments`、`reasoning`），並無裁判全文 `jfull` 欄位。前版重跑腳本誤將摘要當作全文傳入 `step3_check_fidelity()`，導致 `TPHM-114-國審上重訴-4`、`TPDM-114-訴-51` 等引用比對失敗誤判為 `not_found`。修正後 `step2_fetch_cited_fulltext()` 僅採認 `jfull`（絕不以摘要代用），無全文時依規則 5-2 嚴格回傳 `unverified`。
**總計**：掃描 7 件案件、共 **44 筆**引用；相較於 `097ad85` 舊值，立場變動或待補齊核對欄位共 **39 筆**（無全文者依規則 5-2 嚴格標為 `unverified`，不沿用舊 `aligned`）。


## TNHV-113-上-127 程式實跑結果 vs. 規則第四節驗算樣本

| 引用 ID | 程式 `fidelity` | 程式 `attribution` | 程式主標示 | 程式第二標示 | 第四節預期 | 一致 | 說明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `TPSV-107-台上-1445` | `partial` | `obiter` | `partial` | 附帶說明 | `partial` / `obiter` | ✅ | — |
| `TPSV-105-台上-187` | `partial` | `lower_affirmed` | `partial` | 原審見解 | `partial` / `lower_affirmed` | ✅ | — |
| `TPSV-95-台上-2653` | `partial` | `sc_own` | `partial` | — | `partial` / `sc_own` | ✅ | — |
| `TPSV-83-台上-1606` | `partial` | `sc_own` | `partial` | — | `full` / `sc_own` | ⚠️ 差異 | 並列引文含「如僅為求與公路有最近之聯絡…」，83台上1606原文無該句故程式誠實判 partial |
| `TPSV-109-台上-2488` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ | — |
| `TPSV-109-台上-718` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ | — |
| `TPSV-111-台上-77` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ | — |
| `TPSV-110-台上-2771` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ | — |

## TNHV-113-上-127-20260210-1（臺灣高等法院 臺南分院 113 年度上字第 127 號民事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TNDV-112-訴-585` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |
| `TPSV-107-台上-1445` | `aligned` | `partial` | `obiter` | `partial` | 附帶說明 | ⚠️ 變動 |
| `TPSV-105-台上-187` | `aligned` | `partial` | `lower_affirmed` | `partial` | 原審見解 | ⚠️ 變動 |
| `TPSV-95-台上-2653` | `partial` | `partial` | `sc_own` | `partial` | — | — |
| `TPSV-83-台上-1606` | `aligned` | `partial` | `sc_own` | `partial` | — | ⚠️ 變動 |
| `TPSV-109-台上-2488` | `aligned` | `full` | `sc_own` | `aligned` | — | — |
| `TPSV-109-台上-718` | `aligned` | `full` | `sc_own` | `aligned` | — | — |
| `TPSV-111-台上-77` | `aligned` | `full` | `sc_own` | `aligned` | — | — |
| `TPSV-110-台上-2771` | `aligned` | `full` | `sc_own` | `aligned` | — | — |

- 小計：共 9 筆引用，差異/補欄 4 筆。

## TPDM-114-訴-51-20260416-2（臺灣臺北地方法院 114 年度訴字第 51 號刑事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-110-台上-183` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-112-台上-1663` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-112-台上-5249` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-40-台上-86` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-76-台上-4986` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-92-台上-128` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 8 筆引用，差異/補欄 8 筆。

## TPDM-115-審簡-1959-20261130-1（臺灣臺北地方法院 115 年度審簡字第 1959 號刑事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-115-審易-1883` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPDM-113-國審訴-1` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPDM-114-訴-51` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 4 筆引用，差異/補欄 4 筆。

## TPHM-114-國審上重訴-4-20260127-6（臺灣高等法院 114 年度國審上重訴字第 4 號刑事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |
| `TPSV-113-台上-2373` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-113-台上-4487` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-111-台上-700` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-102-台上-170` | `partial` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 5 筆引用，差異/補欄 5 筆。

## TPHV-114-重上-117-20260929-2（臺灣高等法院 114 年度重上字第 117 號民事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDV-112-重訴-1167` | `partial` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHV-111-上-316` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHV-111-家上更一-16` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPDV-106-重訴-643` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-107-台上-521` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-110-台上-1323` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPDV-107-家繼訴-81` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-109-台上-201` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-113-台上-1624` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-114-台上-2238` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-112-台上-704` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 11 筆引用，差異/補欄 11 筆。

## TPHV-114-重上-286-20261103-1（臺灣高等法院 114 年度重上字第 286 號民事判決）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TYDV-113-重訴-164` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |
| `TPSV-113-台簡上-22` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TYDM-114-審金訴-1411` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-115-上訴-514` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TYDM-114-審簡-68` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `ULDM-113-訴-564` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 6 筆引用，差異/補欄 6 筆。

## TPSV-115-台上-1001-20260902-1（最高法院 115 年度台上字第 1001 號民事裁定）

| 引用 ID | `097ad85` 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPHV-114-上-673` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |

- 小計：共 1 筆引用，差異/補欄 1 筆。

