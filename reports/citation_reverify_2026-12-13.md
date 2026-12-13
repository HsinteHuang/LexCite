# 七案引用差異報告（2026-12-13 第四次實跑，P6、P7）

比對基準為 de3248b 的案件 JSON。本次只產出報告，未寫回案件。共 7 案 44 筆引用，主標示變動 **13 筆**，表中以粗體標示。即使主標示不變，也請一併檢查新增的分類欄位。

- 分類為 procedural 5 筆、doctrine 25 筆、fact 11 筆、unknown 1 筆、record 2 筆。
- 事實援引為 supported 11 筆。重上 286 的四筆及重上 117 的兩筆均已脫離 not_found。
- 臺南分院 113 上 127 的八筆見解引用均符合規則第四節。107 台上 1445 依程序駁回後的附帶說明判為 partial / obiter。
- 每筆以第一處 occurrence 的 excerpt 代表該引用。見解引用依步驟 1 取引文，並列引文分別核對。次數包含其他出現位置，未逐處重新裁定。共同敘述多案的引文可能包含其他審級的要素，partial 仍需人工複核。
- 使用既有 fjudUrl 對應的司法院裁判頁面，僅取本文，排除 HTML 註解與行號。83 台上 1606 採官方 PDF 文字層。40 台上 86、76 台上 4986 的 PDF 文字辨識品質不足，保留 unverified。兩筆卷證缺原卷，判決書不代替卷證。115 審易 1883 類型待人工確認。
- 事實相符僅及於程式辨識且可比對的要素。4 筆被引裁判以代號或身分呈現，姓名未核對，不表示已確認身分。刑事案件的罪名、審級與多人結果仍需複核。

## TNHV-113-上-127-20260210-1

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TNDV-112-訴-585 | 3 | procedural | indirect_lower | indirect_lower | — |
| TPSV-107-台上-1445 | 1 | doctrine | partial | partial | partial / obiter |
| TPSV-105-台上-187 | 1 | doctrine | partial | partial | partial / lower_affirmed |
| TPSV-95-台上-2653 | 1 | doctrine | partial | partial | partial / sc_own |
| TPSV-83-台上-1606 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-109-台上-2488 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-109-台上-718 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-111-台上-77 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-110-台上-2771 | 1 | doctrine | aligned | aligned | full / sc_own |

## TPDM-114-訴-51-20260416-2

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TPDM-113-國審訴-1 | 1 | fact | unverified | **aligned** | supported |
| TPHM-114-國審上重訴-4 | 1 | fact | unverified | **aligned** | supported |
| TPSM-110-台上-183 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSM-112-台上-1663 | 1 | doctrine | partial | partial | partial / sc_own |
| TPSM-112-台上-5249 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSM-40-台上-86 | 1 | doctrine | unverified | unverified | unverified / unknown |
| TPSM-76-台上-4986 | 1 | doctrine | unverified | unverified | unverified / unknown |
| TPSM-92-台上-128 | 1 | doctrine | aligned | aligned | full / sc_own |

## TPDM-115-審簡-1959-20261130-1

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TPDM-115-審易-1883 | 1 | unknown | unverified | unverified | — |
| TPDM-113-國審訴-1 | 1 | fact | unverified | **aligned** | supported |
| TPHM-114-國審上重訴-4 | 1 | fact | unverified | **aligned** | supported |
| TPDM-114-訴-51 | 2 | fact | unverified | **aligned** | supported |

## TPHM-114-國審上重訴-4-20260127-6

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TPDM-113-國審訴-1 | 2 | procedural | indirect_lower | indirect_lower | — |
| TPSV-113-台上-2373 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-113-台上-4487 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-111-台上-700 | 1 | doctrine | partial | partial | partial / unknown |
| TPSV-102-台上-170 | 1 | doctrine | partial | partial | partial / unknown |

## TPHV-114-重上-117-20260929-2

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TPDV-112-重訴-1167 | 3 | procedural | partial | **indirect_lower** | — |
| TPHV-111-上-316 | 3 | fact | not_found | **aligned** | supported（被引裁判以代號呈現，姓名未核對） |
| TPHV-111-家上更一-16 | 3 | fact | not_found | **aligned** | supported（被引裁判以代號呈現，姓名未核對） |
| TPDV-106-重訴-643 | 3 | record | unverified | unverified | unverified |
| TPSV-107-台上-521 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-110-台上-1323 | 1 | doctrine | partial | partial | partial / sc_own |
| TPDV-107-家繼訴-81 | 2 | record | partial | **unverified** | unverified |
| TPSV-109-台上-201 | 1 | doctrine | not_found | not_found | not_found / unknown |
| TPSV-113-台上-1624 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-114-台上-2238 | 1 | doctrine | aligned | aligned | full / sc_own |
| TPSV-112-台上-704 | 1 | doctrine | aligned | aligned | full / sc_own |

## TPHV-114-重上-286-20261103-1

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TYDV-113-重訴-164 | 3 | procedural | indirect_lower | indirect_lower | — |
| TPSV-113-台簡上-22 | 1 | doctrine | aligned | aligned | full / sc_own |
| TYDM-114-審金訴-1411 | 1 | fact | not_found | **aligned** | supported（被引裁判以代號呈現，姓名未核對） |
| TPHM-115-上訴-514 | 1 | fact | not_found | **aligned** | supported |
| TYDM-114-審簡-68 | 1 | fact | not_found | **aligned** | supported |
| ULDM-113-訴-564 | 1 | fact | not_found | **aligned** | supported（被引裁判以代號呈現，姓名未核對） |

## TPSV-115-台上-1001-20260902-1

| 引用 ID | 次數 | citationType | 舊主標示 | 新主標示 | factSupport 或 fidelity / attribution |
|---|---:|---|---|---|---|
| TPHV-114-上-673 | 2 | procedural | indirect_lower | indirect_lower | — |

## 姓名未核對及見解部分支持逐筆抽查

4 筆事實援引依 F-2 排除當事人欄，列出未能核對的姓名，不推定代號對應。另 7 筆見解引用的未匹配分句可能包含已能對上的片段。每列摘錄同一被引裁判中的相關文字，供人工判斷改寫、併句與代號差異。點選字號可開啟司法院原文。

| 引用方 → 被引裁判 | 未核對姓名或未匹配分句 | 原文對照及說明 |
|---|---|---|
| TNHV-113-上-127 → [TPSV-107-台上-1445](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSV,107,%E5%8F%B0%E4%B8%8A,1445,20190612,1) | 參諸民法第779條第4項規定於98年1月23日增訂時之立法理由<br>揭櫫該條第4項訴訟性質係屬形成之訴<br>對於何謂鄰地之損害最少之處所及方法<br>審理法院不受當事人聲明之拘束，得依職權認定之<br>若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時 | 「即非形成之訴，而係確認之訴，法院應受其聲明所拘束」<br>末查段支持確認之訴的結論。未對到立法理由及前提各句。 |
| TNHV-113-上-127 → [TPSV-105-台上-187](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSV,105,%E5%8F%B0%E4%B8%8A,187,20160127) | 鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地 | 「已足敷一般汽車通行」、「其目的既不在解決土地之建築問題」<br>原審分別敘述通行事實與建築問題，未對到合併後的結論句。 |
| TNHV-113-上-127 → [TPSV-95-台上-2653](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSV,95,%E5%8F%B0%E4%B8%8A,2653,20061124) | 尚不得依該規定主張通行他人土地，其目的既不在解決土地之建築問題<br>自不能僅以建築法或建築技術上之規定為立論之基礎<br>應限於必要程度，選擇鄰地損害最少之處所為之<br>鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地 | 「如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人之土地」<br>可對到便利通行部分，後接的建築限制及汽車通行結論未對齊。 |
| TPDM-114-訴-51 → [TPSM-112-台上-1663](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSM%2c112%2c%e5%8f%b0%e4%b8%8a%2c1663%2c20240530%2c1) | 具保證人地位之行為人，客觀上並非不能注意<br>違反注意義務，於客觀上可歸責於其過失行為而具相當因果關係<br>即應就其預見可能性之結果負過失犯罪責 | 「如自願承擔義務、最近親屬、危險共同體、違背義務之危險前行為及對危險源監督義務者，均具有保證人地位」<br>可對到保證人地位，後續過失責任分句未完整匹配。 |
| TPHM-114-國審上重訴-4 → [TPSV-111-台上-700](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSM%2c111%2c%e5%8f%b0%e4%b8%8a%2c700%2c20221229%2c1) | 公約第3條第1項所稱「優先考量」意味著<br>應考慮到倘不突顯兒童利益，兒童利益就會遭到忽視……並依個案類型及情節等有利或不利兒童之具體情況 | 「前述「優先考量」就意味著」、「而係應考慮到是否不突顯兒童的利益，兒童的利益就會遭到忽視之結果」、「並依個案類型、情節等有利不利兒童之具體情況」<br>有近義表述及跨句省略，宜人工確認。 |
| TPHM-114-國審上重訴-4 → [TPSV-102-台上-170](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSM%2c102%2c%e5%8f%b0%e4%b8%8a%2c170%2c20130110) | 在法無明文規定不得上訴之情形，尚不得憑此限制檢察官之上訴，認其上訴不合法 | 「則在法無明文規定不得上訴之情形（如刑事訴訟法第四百五十五條之一第二項），尚不得以此作為限制檢察官之上訴」<br>原文插入例示，後接文字不同，宜人工確認。 |
| TPHV-114-重上-117 → [TPHV-111-上-316](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPHV%2c111%2c%e4%b8%8a%2c316%2c20230711%2c1) | 姓名未核對（不計缺漏）<br>唐○雄 | 「應給付上訴人新臺幣捌萬伍仟陸佰參拾捌元」<br>主文第二項以身分代稱受領人。姓名僅出現在當事人欄，依 F-2 排除。 |
| TPHV-114-重上-117 → [TPHV-111-家上更一-16](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPHU%2c111%2c%e5%ae%b6%e4%b8%8a%e6%9b%b4%e4%b8%80%2c16%2c20230118%2c1) | 姓名未核對（不計缺漏）<br>李○菈、李○緯 | 「被上訴人應連帶給付上訴人新臺幣肆佰捌拾貳萬伍仟元」<br>主文第二項以身分代稱。李○菈在當事人欄及主張段出現，另一人有代碼，無從確認是否為李○緯。 |
| TPHV-114-重上-117 → [TPSV-110-台上-1323](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TPSV%2c110%2c%e5%8f%b0%e4%b8%8a%2c1323%2c20210528%2c1) | 倘綜合其他情狀，證明由一方取得財產登記他方名下後<br>仍持續行使該財產之所有權能並負擔義務者 | 「證明借名登記契約成立之證據資料，不以直接證據為限」、「非不得憑此等間接事實，推理證明彼等間存有借名登記契約」<br>原文談間接證明，未完整對到登記後持續行使權能及負擔義務的要件。 |
| TPHV-114-重上-286 → [TYDM-114-審金訴-1411](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=TYDM%2c114%2c%e5%af%a9%e9%87%91%e8%a8%b4%2c1411%2c20250627%2c1) | 姓名未核對（不計缺漏）<br>李○穎、郭○谷 | 「甲○○犯三人以上共同詐欺取財罪」、「丙○○犯三人以上共同詐欺取財罪」<br>主文只見代號。不能依當事人欄的順序推定兩人各自對應的代號。 |
| TPHV-114-重上-286 → [ULDM-113-訴-564](https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=ULDM%2c113%2c%e8%a8%b4%2c564%2c20250206%2c1) | 姓名未核對（不計缺漏）<br>康○娥 | 「介紹乙○○向通訊軟體LINE」、「貸款新臺幣（下同）800,000元」<br>金額與 80 萬元一致，犯罪事實以乙○○代稱，未能對應引文姓名。 |

## 複核重點

- 臺北地院 114 訴 51 的兩筆引用分開核對。一審核對凌虐致死與無期徒刑，二審核對上訴駁回。結果語不互借。
- 臺北地院 115 審簡 1959 的並列字號共用「刑事判決有罪」。二審另見原判決認定及從一重論處的理由，單憑上訴駁回不能推出有罪。另案過失致死與其餘無罪部分分開處理。
- 高院 115 上訴 514 的「新舊法比較」載有「本案被告所犯一般洗錢罪」，已恢復納入核對。
- P6 的罪名衝突、全部撤銷與一部撤銷由反例測試驗證。P7 使前次報告的 4 筆事實部分相符改為可核對要素相符，姓名未核對。主標示變動數係對照現行案件 JSON。
