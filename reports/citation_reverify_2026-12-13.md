# LexCite 既有 7 件案件引用重新核對差異報告（2026-12-13 第 3 批修訂版）

依據 `Citation_Verify_Rules.md`（含第 3 批項目 13 Step 0 `citationType` / Step F `factSupport`、項目 15 歸屬規則收斂，以及方案 B、勘誤 G1–G4）及 `scripts/verify_citations.py` 重新核對 `src/data/cases/*.json` 全部 7 件案件之引用結果（僅產出差異報告，待確認後再寫回 7 件 JSON）。

- **基準舊值來源**：`097ad85`（第 2 批開始前）之各案件 JSON `primaryStance`（項目 14 新增 `citationType` 與 `factSupport` 欄位）。
- **全文來源**：司法院裁判書系統（FJUD）快取全文（`/tmp/fjud_cache/`，含 26 筆已抓取全文；未抓取或無法取得全文者依規則 5-2 嚴格標為 `unverified`）。

**總計**：掃描 7 件案件、共 **44 筆**引用；分類統計：`doctrine` 25 筆、`fact` 12 筆、`record` 1 筆、`procedural` 5 筆；立場變動或非 `doctrine` 分類更新共 **28 筆**。

## TNHV-113-上-127 程式實跑結果 vs. 規則第四節驗算樣本

| 引用 ID | `citationType` | 程式 `fidelity` | 程式 `attribution` | 程式主標示 | 程式第二標示 | 第四節預期 | 一致 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPSV-107-台上-1445` | `doctrine` | `partial` | `obiter` | `partial` | 附帶說明 | `partial` / `obiter` | ✅ |
| `TPSV-105-台上-187` | `doctrine` | `partial` | `lower_affirmed` | `partial` | 原審見解 | `partial` / `lower_affirmed` | ✅ |
| `TPSV-95-台上-2653` | `doctrine` | `partial` | `sc_own` | `partial` | — | `partial` / `sc_own` | ✅ |
| `TPSV-83-台上-1606` | `doctrine` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ |
| `TPSV-109-台上-2488` | `doctrine` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ |
| `TPSV-109-台上-718` | `doctrine` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ |
| `TPSV-111-台上-77` | `doctrine` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ |
| `TPSV-110-台上-2771` | `doctrine` | `full` | `sc_own` | `aligned` | — | `full` / `sc_own` | ✅ |

## TNHV-113-上-127-20260210-1（臺灣高等法院 臺南分院 113 年度上字第 127 號民事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TNDV-112-訴-585` | `procedural` | `indirect_lower` | — | — | `indirect_lower` | — | 🏷️ 分類 |
| `TPSV-107-台上-1445` | `doctrine` | `aligned` | `partial` | `obiter` | `partial` | 附帶說明 | ⚠️ 變動 |
| `TPSV-105-台上-187` | `doctrine` | `aligned` | `partial` | `lower_affirmed` | `partial` | 原審見解 | ⚠️ 變動 |
| `TPSV-95-台上-2653` | `doctrine` | `partial` | `partial` | `sc_own` | `partial` | — | 📝 補欄 |
| `TPSV-83-台上-1606` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-109-台上-2488` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-109-台上-718` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-111-台上-77` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-110-台上-2771` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |

- 小計：共 9 筆引用，立場變動或非 `doctrine` 分類更新 3 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPDM-114-訴-51-20260416-2（臺灣臺北地方法院 114 年度訴字第 51 號刑事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPSM-110-台上-183` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSM-112-台上-1663` | `doctrine` | `aligned` | `partial` | `sc_own` | `partial` | — | ⚠️ 變動 |
| `TPSM-112-台上-5249` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSM-40-台上-86` | `doctrine` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-76-台上-4986` | `doctrine` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-92-台上-128` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |

- 小計：共 8 筆引用，立場變動或非 `doctrine` 分類更新 5 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPDM-115-審簡-1959-20261130-1（臺灣臺北地方法院 115 年度審簡字第 1959 號刑事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-115-審易-1883` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPDM-113-國審訴-1` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPDM-114-訴-51` | `fact` | `aligned` | `unverified` (fact) | — | `unverified` | 未核對 | ⚠️ 變動 |

- 小計：共 4 筆引用，立場變動或非 `doctrine` 分類更新 4 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPHM-114-國審上重訴-4-20260127-6（臺灣高等法院 114 年度國審上重訴字第 4 號刑事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `procedural` | `indirect_lower` | — | — | `indirect_lower` | — | 🏷️ 分類 |
| `TPSV-113-台上-2373` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-113-台上-4487` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-111-台上-700` | `doctrine` | `aligned` | `partial` | `unknown` | `partial` | — | ⚠️ 變動 |
| `TPSV-102-台上-170` | `doctrine` | `partial` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |

- 小計：共 5 筆引用，立場變動或非 `doctrine` 分類更新 3 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPHV-114-重上-117-20260929-2（臺灣高等法院 114 年度重上字第 117 號民事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDV-112-重訴-1167` | `procedural` | `partial` | — | — | `indirect_lower` | — | ⚠️ 變動 |
| `TPHV-111-上-316` | `fact` | `aligned` | `supported` (fact) | — | `aligned` | 事實相符 | 🏷️ 分類 |
| `TPHV-111-家上更一-16` | `fact` | `aligned` | `partial` (fact) | — | `partial` | 部分相符 | ⚠️ 變動 |
| `TPDV-106-重訴-643` | `record` | `aligned` | — | — | `unverified` | 未核對 | ⚠️ 變動 |
| `TPSV-107-台上-521` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-110-台上-1323` | `doctrine` | `aligned` | `partial` | `sc_own` | `partial` | — | ⚠️ 變動 |
| `TPDV-107-家繼訴-81` | `unknown` | `aligned` | `partial` | `unknown` | `partial` | — | ⚠️ 變動 |
| `TPSV-109-台上-201` | `doctrine` | `aligned` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSV-113-台上-1624` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-114-台上-2238` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TPSV-112-台上-704` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |

- 小計：共 11 筆引用，立場變動或非 `doctrine` 分類更新 7 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPHV-114-重上-286-20261103-1（臺灣高等法院 114 年度重上字第 286 號民事判決）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TYDV-113-重訴-164` | `procedural` | `indirect_lower` | — | — | `indirect_lower` | — | 🏷️ 分類 |
| `TPSV-113-台簡上-22` | `doctrine` | `aligned` | `full` | `sc_own` | `aligned` | — | 📝 補欄 |
| `TYDM-114-審金訴-1411` | `fact` | `aligned` | `supported` (fact) | — | `aligned` | 事實相符 | 🏷️ 分類 |
| `TPHM-115-上訴-514` | `fact` | `aligned` | `supported` (fact) | — | `aligned` | 事實相符 | 🏷️ 分類 |
| `TYDM-114-審簡-68` | `fact` | `aligned` | `supported` (fact) | — | `aligned` | 事實相符 | 🏷️ 分類 |
| `ULDM-113-訴-564` | `fact` | `aligned` | `partial` (fact) | — | `partial` | 部分相符 | ⚠️ 變動 |

- 小計：共 6 筆引用，立場變動或非 `doctrine` 分類更新 5 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。

## TPSV-115-台上-1001-20260902-1（最高法院 115 年度台上字第 1001 號民事裁定）

| 引用 ID | `citationType` | `097ad85` 舊 `primaryStance` | 新 `fidelity` / `factSupport` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPHV-114-上-673` | `procedural` | `indirect_lower` | — | — | `indirect_lower` | — | 🏷️ 分類 |

- 小計：共 1 筆引用，立場變動或非 `doctrine` 分類更新 1 筆（其餘為補齊 `citationType` / `fidelity` / `attribution`）。
