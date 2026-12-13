# LexCite 既有 7 件案件引用重新核對差異報告（2026-12-13）

依據 `Citation_Verify_Rules.md`（方案 B）與 `scripts/verify_citations.py` 重新核對 `src/data/cases/*.json` 全部 7 件案件之引用結果（僅產出差異報告，待確認後再寫回其餘 6 件 JSON；`TNHV-113-上-127-20260210-1.json` 已於項目 9 更新）。

**總計**：掃描 7 件案件、共 **44 筆**引用；其中立場變動或待補齊核對欄位共 **42 筆**（無法取得原文者依規則 5-2 標為 `unverified`，不沿用舊 `aligned`）。

## TNHV-113-上-127-20260210-1（臺灣高等法院 臺南分院 113 年度上字第 127 號民事判決）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TNDV-112-訴-585` | `indirect_lower` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSV-107-台上-1445` | `partial` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSV-105-台上-187` | `partial` | `partial` | `lower_affirmed` | `partial` | 原審見解 | — |
| `TPSV-95-台上-2653` | `partial` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSV-83-台上-1606` | `aligned` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSV-109-台上-2488` | `aligned` | `full` | `sc_own` | `aligned` | — | — |
| `TPSV-109-台上-718` | `aligned` | `full` | `lower_affirmed` | `lower_affirmed` | — | ⚠️ 變動 |
| `TPSV-111-台上-77` | `aligned` | `partial` | `sc_own` | `partial` | — | ⚠️ 變動 |
| `TPSV-110-台上-2771` | `aligned` | `partial` | `sc_own` | `partial` | — | ⚠️ 變動 |

- 小計：共 9 筆引用，差異/補欄 7 筆。

## TPDM-114-訴-51-20260416-2（臺灣臺北地方法院 114 年度訴字第 51 號刑事判決）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `aligned` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPSM-110-台上-183` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-112-台上-1663` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-112-台上-5249` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-40-台上-86` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-76-台上-4986` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSM-92-台上-128` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 8 筆引用，差異/補欄 8 筆。

## TPDM-115-審簡-1959-20261130-1（臺灣臺北地方法院 115 年度審簡字第 1959 號刑事判決）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-115-審易-1883` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPDM-113-國審訴-1` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-114-國審上重訴-4` | `aligned` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |
| `TPDM-114-訴-51` | `aligned` | `not_found` | `unknown` | `not_found` | — | ⚠️ 變動 |

- 小計：共 4 筆引用，差異/補欄 4 筆。

## TPHM-114-國審上重訴-4-20260127-6（臺灣高等法院 114 年度國審上重訴字第 4 號刑事判決）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPDM-113-國審訴-1` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |
| `TPSV-113-台上-2373` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-113-台上-4487` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-111-台上-700` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPSV-102-台上-170` | `partial` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 5 筆引用，差異/補欄 5 筆。

## TPHV-114-重上-117-20260929-2（臺灣高等法院 114 年度重上字第 117 號民事判決）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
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

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TYDV-113-重訴-164` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |
| `TPSV-113-台簡上-22` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TYDM-114-審金訴-1411` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TPHM-115-上訴-514` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `TYDM-114-審簡-68` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |
| `ULDM-113-訴-564` | `aligned` | `unverified` | `unknown` | `unverified` | — | ⚠️ 變動 |

- 小計：共 6 筆引用，差異/補欄 6 筆。

## TPSV-115-台上-1001-20260902-1（最高法院 115 年度台上字第 1001 號民事裁定）

| 引用 ID | 舊 `primaryStance` | 新 `fidelity` | 新 `attribution` | 新主標示 (`primaryStance`) | 第二標示 | 變動 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| `TPHV-114-上-673` | `indirect_lower` | `unverified` | `unknown` | `indirect_lower` | — | 📝 補欄 |

- 小計：共 1 筆引用，差異/補欄 1 筆。

