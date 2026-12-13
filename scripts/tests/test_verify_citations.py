#!/usr/bin/env python3
"""
Regression test suite for Citation_Verify_Rules.md (8 verification samples from TNHV-113-上-127,
plus G1 / G2 / G3 rule tests).

Fixtures use verbatim structural excerpts from the cited Supreme Court judgments
per Citation_Verify_Rules.md Section 4 "原文查證紀錄" (never full judgment dumps).
Every test extracts its quote via `step1_extract_quote()`, and parallel citations
share the exact same extracted quote (Rule 1-3, Rule 3-5 G2).

Run with:
  python3 -m unittest -v scripts/tests/test_verify_citations.py
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from verify_citations import step1_extract_quote, verify_citation, stepF_verify_fact_support  # noqa: E402


# Verbatim structural excerpts from cited Supreme Court judgments (source URL & section noted)
FIXTURE_TEXTS = {
    # Source: 司法院裁判書系統 TPSV,107,台上,1445,20190612,1（程序駁回後「末查……附此敘明」，依原文查證紀錄）
    "TPSV-107-台上-1445": (
        "依首揭說明，應認其上訴為不合法。末查上訴人於第一審原以……"
        "其先、備位之訴，既均以特定部分土地為請求範圍，即非形成之訴，而係確認之訴，法院應受其聲明所拘束。"
        "……原審自無從就該先位之訴為審理、判決，附此敘明。"
    ),
    # Source: 元照出版 https://www.angle.com.tw/news/post27.aspx?ip=7554 & 司法院 TPSV,105,台上,187,20160127（「原審以：……為其心證之所由得」）
    "TPSV-105-台上-187": (
        "原審以：按土地因與公路無適宜之聯絡，致不能為通常使用時，除因土地所有人之任意行為所生者外，土地所有人得通行周圍地以至公路，民法第七百八十七條第一項定有明文。"
        "所謂通常使用，係指一般人車得以進出而聯絡通路至公路之情形；所謂公路，係指公眾通行之道路。"
        "鄰地通行權為土地所有權之擴張，目的在解決與公路無適宜聯絡之土地之通行問題，如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人土地，"
        "其目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之，為其心證之所由得。"
        "經核於法並無違誤。"
    ),
    # Source: LawPlayer https://lawplayer.com/valuable-judgment/646b3213c3e2a9cc78b1b848 理由段 & 司法院 TPSV,95,台上,2653,20061124
    "TPSV-95-台上-2653": (
        "原審係以：兩造系爭土地位置如附圖所示，為其心證之所由得。經核於法並無違誤。"
        "按民法第七百八十七條第一項所定之通行權，係為促進袋地之利用，而令周圍地所有人負容忍通行之義務，其目的在解決與公路無適宜聯絡之土地之通行問題；"
        "如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人之土地。"
    ),
    # Source: LawPlayer https://lawplayer.com/valuable-judgment/646b3015c3e2a9cc78b18d01 理由段 & 司法院 TPSV,83,台上,1606,19940624,1
    "TPSV-83-台上-1606": (
        "原審以：系爭土地已有通路，為其判斷之基礎。"
        "按鄰地通行權為鄰地所有權之擴張，其目的在解決與公路無適宜聯絡之土地之通行問題，自應限於必要之程度，且應選擇對鄰地損害最少之處所為之。"
        "其目的並不在解決鄰地之建築上之問題，自不能僅以建築法或建築技術上之規定為立論之基礎。"
        "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地。"
    ),
    # Source: 司法院 TPSV,109,台上,2488,20201216,1（「四、本院之判斷：」）
    "TPSV-109-台上-2488": (
        "四、本院之判斷："
        "又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題，非在當然使袋地所有人得以最大利益使用土地，"
        "法院適用上開規定，應秉持周圍地損害最少原則，斟酌袋地之位置、地勢、面積、用途、社會環境變化等因素，"
        "比較衡量袋地及周圍地所有人雙方之利益及損害，綜合判斷可供通行之處所及方法，始符袋地通行權之本旨。"
    ),
    # Source: 司法院 TPSV,109,台上,718,20210121,1（依原文查證紀錄保留「三、上訴論旨」「四、按取捨證據……又民法物權編……」及「經核於法洵無違背」）
    "TPSV-109-台上-718": (
        "三、上訴論旨略以：原審未斟酌系爭土地之利用價值，違背法令云云。"
        "四、按取捨證據、認定事實屬於事實審法院之職權，除有違反經驗法則或論理法則外，不得任意指摘為違法，以為上訴理由。"
        "又民法物權編規定鄰地通行權之功能，旨在解決與公路無適宜聯絡袋地之通行問題，其目的乃為調和土地之相鄰關係，使土地與公路有適宜之聯絡，得為通常之使用，"
        "而所謂通常使用，係指在通常之情形下，一般人車得以進出並聯絡至公路而言，並不在解決建築設計施工編第五章特定建築物之興建規劃或通行問題。"
        "原審本於認事、採證之職權行使，為上訴人敗訴之判決，經核於法洵無違背。"
    ),
    # Source: 元照出版 https://www.angle.com.tw/news/post27.aspx?ip=7554 & 司法院 TPSV,111,台上,77,20220119,1
    "TPSV-111-台上-77": (
        "四、本院之判斷："
        "惟前開建築技術規則等法規命令，雖係法官於個案酌定開設道路通行方案時之重要參考，然僅為規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束。"
        "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
        "申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡（例如倘依該規定酌定通行之道路面積大於袋地面積，是否符合利益衡量原則）加以審酌，方屬適法。"
    ),
    # Source: 房地產專業律師 https://sf-realestatelawyer.com/newsdetail_2_1148.html & 司法院 TPSV,110,台上,2771,20211214,1
    "TPSV-110-台上-2771": (
        "四、本院之判斷："
        "惟前開「建築設計施工編」等法規命令，固為法官於個案酌定開設道路通行方案時之重要參考，惟僅係規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束；"
        "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
        "從而，法官仍應依個案之具體情況，為雙方利益與損害之權衡（例如倘依該規定酌定通行之道路面積大於袋地面積，是否符合利益衡量原則）加以審酌，方屬適法。"
    ),
}


def fixture_provider(case_id: str, _fjud_id: str | None = None) -> str | None:
    return FIXTURE_TEXTS.get(case_id)


class TestVerifyCitations(unittest.TestCase):
    def test_107_1445_g1_period_extension_and_partial_obiter(self):
        # Verbatim TNHV 113上127 ㈡: period before '惟若' -> G1 extends backward to include legislative intent sentence.
        para = (
            "參諸民法第779條第4項規定於98年1月23日增訂時之立法理由，揭櫫該條第4項訴訟性質係屬形成之訴，"
            "對於何謂鄰地之損害最少之處所及方法，審理法院不受當事人聲明之拘束，得依職權認定之。"
            "惟若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，"
            "此際，法院即應受當事人聲明之拘束（最高法院107年度台上字第1445號民事裁定意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("107年度台上字第1445號"))
        self.assertIn("參諸民法第779條第4項規定於98年1月23日增訂時之立法理由", quote)

        res = verify_citation(quote, "TPSV-107-台上-1445", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "partial")
        self.assertEqual(res.attribution, "obiter")
        self.assertEqual(res.primary_stance, "partial")
        self.assertEqual(res.secondary_label, "附帶說明")
        self.assertTrue(any("立法理由" in c for c in res.missing_clauses))

    def test_parallel_105_187_and_95_2653_and_83_1606_g2_conclusion(self):
        # Verbatim TNHV 113上127 ㈢ + Rule 3-5 (G2) parallel conclusion-clause evaluation.
        para = (
            "次按鄰地通行權為土地所有權之擴張，目的在解決與公路無適宜聯絡之土地之通行問題，"
            "如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人土地，"
            "其目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之；"
            "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地"
            "（最高法院105年度台上字第187號、95年度台上字第2653號、83年度台上字第1606號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("105年度台上字第187號"))

        r105 = verify_citation(quote, "TPSV-105-台上-187", fulltext_provider=fixture_provider, is_parallel=True)
        self.assertEqual(r105.fidelity, "partial")
        self.assertEqual(r105.attribution, "lower_affirmed")
        self.assertEqual(r105.primary_stance, "partial")
        self.assertEqual(r105.secondary_label, "原審見解")

        r95 = verify_citation(quote, "TPSV-95-台上-2653", fulltext_provider=fixture_provider, is_parallel=True)
        self.assertEqual(r95.fidelity, "partial")
        self.assertEqual(r95.attribution, "sc_own")
        self.assertEqual(r95.primary_stance, "partial")
        self.assertIsNone(r95.secondary_label)

        r83 = verify_citation(quote, "TPSV-83-台上-1606", fulltext_provider=fixture_provider, is_parallel=True)
        self.assertEqual(r83.fidelity, "full")
        self.assertEqual(r83.attribution, "sc_own")
        self.assertEqual(r83.primary_stance, "aligned")
        self.assertIsNotNone(r83.omitted_text)
        self.assertIn("由並列他案支持", r83.omitted_text)
        self.assertTrue(len(r83.missing_clauses) > 0)

    def test_109_2488_full_sc_own(self):
        para = (
            "又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題，非在當然使袋地所有人得以最大利益使用土地，"
            "法院適用上開規定，應秉持周圍地損害最少原則，斟酌袋地之位置、地勢、面積、用途、社會環境變化等因素，"
            "比較衡量袋地及周圍地所有人雙方之利益及損害，綜合判斷可供通行之處所及方法，始符袋地通行權之本旨"
            "（最高法院109年度台上字第2488號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("109年度台上字第2488號"))
        res = verify_citation(quote, "TPSV-109-台上-2488", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "full")
        self.assertEqual(res.attribution, "sc_own")
        self.assertEqual(res.primary_stance, "aligned")

    def test_109_718_g3_you_continuation_and_trailing_jinghe(self):
        # G3: '三、上訴論旨' before '四、按取捨證據……。又民法物權編……經核於法洵無違背' -> sc_own.
        para = (
            "再按民法物權編規定鄰地通行權之功能，旨在解決與公路無適宜聯絡袋地之通行問題，其目的乃為調和土地之相鄰關係，"
            "使土地與公路有適宜之聯絡，得為通常之使用，而所謂通常使用，係指在通常之情形下，一般人車得以進出並聯絡至公路而言，"
            "並不在解決建築設計施工編第五章特定建築物之興建規劃或通行問題（最高法院109年度台上字第718號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("109年度台上字第718號"))
        res = verify_citation(quote, "TPSV-109-台上-718", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "full")
        self.assertEqual(res.attribution, "sc_own")
        self.assertEqual(res.primary_stance, "aligned")

    def test_parallel_111_77_and_110_2771_full_sc_own(self):
        # Rule 1-3: Both parallel citations verified against the exact same extracted quote.
        para = (
            "復按建築技術規則等法規命令（如建築技術規則建築設計施工編第2條第1項規定），雖係法官於個案酌定開設道路通行方案時之重要參考，"
            "然僅為規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束。"
            "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
            "申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡加以審酌，方屬適法"
            "（最高法院111年度台上字第77號、110年度台上字第2771號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("111年度台上字第77號"))
        r77 = verify_citation(quote, "TPSV-111-台上-77", fulltext_provider=fixture_provider, is_parallel=True)
        self.assertEqual(r77.fidelity, "full")
        self.assertEqual(r77.attribution, "sc_own")
        self.assertEqual(r77.primary_stance, "aligned")
        self.assertIsNotNone(r77.omitted_text)
        self.assertIn("道路面積大於袋地面積", r77.omitted_text)

        r2771 = verify_citation(quote, "TPSV-110-台上-2771", fulltext_provider=fixture_provider, is_parallel=True)
        self.assertEqual(r2771.fidelity, "full")
        self.assertEqual(r2771.attribution, "sc_own")
        self.assertEqual(r2771.primary_stance, "aligned")

    def test_g1_stops_at_prior_citation_parenthesis(self):
        para = (
            "甲說認為應採嚴格標準（最高法院100年度台上字第1號判決意旨參照）。"
            "惟乙說認為應衡平考量（最高法院101年度台上字第2號判決意旨參照）。"
        )
        q = step1_extract_quote(para, para.index("101年度台上字第2號"))
        self.assertEqual(q, "惟乙說認為應衡平考量")

    def test_unverified_never_defaults_to_aligned(self):
        res = verify_citation("任意引文句子", "TPSV-999-台上-9999", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "unverified")
        self.assertEqual(res.primary_stance, "unverified")

    def test_mixed_paragraph_uses_own_citation(self):
        first = "法律見解（最高法院113年度台簡上字第22號判決意旨參照）"
        second = "經原法院114年度審金訴字第1411號刑事判決在案"
        for sep in ("。", "，"):
            para = first + sep + second
            res = verify_citation(second, "B", paragraph=para)
            self.assertEqual(res.citation_type, "fact")
            self.assertEqual(verify_citation("法律見解", "A", paragraph=para).citation_type, "doctrine")
            self.assertNotIn("參照", step1_extract_quote(para, para.index("114年度")))

    def test_finality_requires_evidence(self):
        quote = "李○穎幫助犯詐欺取財罪，經刑事判決確定"
        for charge in ("幫助犯", "幫助"):
            text = f"主文李＊穎{charge}詐欺取財罪。理由略。如不服本判決，本件得上訴。"
            self.assertEqual(stepF_verify_fact_support(quote, text)[:3],
                             ("supported", [], "確定與否未查證"))
            self.assertEqual(stepF_verify_fact_support(quote, text, appeal_pending=True)[0], "partial")

    def test_conflicting_dispositions(self):
        for quote, order in (
            ("李○穎犯三人以上共同詐欺取財罪", "李○穎無罪"),
            ("李○穎犯詐欺取財罪", "李○穎犯竊盜罪"),
            ("李○穎犯詐欺取財罪", "李○穎無罪。郭○谷犯詐欺取財罪"),
            ("李○穎應給付300元", "原告之訴及假執行之聲請均駁回"),
            ("李○穎無罪", "李○穎犯竊盜罪"),
        ):
            text = f"被告李○穎 主 文 {order}。理由：公訴意旨略以：{quote}。"
            with self.subTest(order=order):
                result = stepF_verify_fact_support(quote, text)
                self.assertEqual(result[0], "not_supported")
                self.assertEqual(result[3], "主文")

    def test_only_findings_supply_facts(self):
        for marker in ("公訴意旨", "起訴書記載", "原告主張", "被告辯稱"):
            text = f"被告李○穎 主文上訴駁回。理由：{marker}略以：有爭議。李○穎應給付300元。"
            self.assertEqual(stepF_verify_fact_support("李○穎應給付300元", text)[0], "not_supported")
            self.assertEqual(stepF_verify_fact_support("李○穎應給付300元",
                             text + "經查，李○穎應給付300元。")[0], "supported")

    def test_partial_dismissal_preserves_award(self):
        text = "主文：李○穎應給付300元。原告其餘之訴駁回。"
        self.assertEqual(stepF_verify_fact_support("李○穎應給付300元", text)[0], "supported")

    def test_record_requires_separate_source(self):
        quote = "調閱他案卷宗，李○穎應給付300元"
        result = verify_citation(quote, "B", cited_fulltext="主文李○穎應給付300元。")
        self.assertEqual(result.fact_support, "unverified")

    def test_local_appeal_is_not_pending_proof(self):
        from unittest.mock import patch
        quote = "經刑事判決確定，李○穎犯竊盜罪"
        with patch("verify_citations._has_local_upper_judgment", return_value=True):
            result = verify_citation(quote, "B", cited_fulltext="主文李○穎犯竊盜罪。")
        self.assertEqual(result.fact_support, "supported")
        self.assertIn("上級審", result.omitted_text)

    def test_step0_four_types_and_step_f(self):
        from verify_citations import step0_classify_citation_type

        # 0-1 procedural
        p_proc = "上訴人對於中華民國113年11月15日臺灣桃園地方法院113年度重訴字第164號第一審判決提起上訴"
        self.assertEqual(step0_classify_citation_type(p_proc, p_proc, is_indirect_lower=True), "procedural")

        # 0-2 doctrine: TPSV-109-台上-201 with 意旨參照 MUST stay doctrine and run verbatim check (-> not_found)
        p_201 = "⑴按民事訴訟之誠信原則與禁反言法理，當事人於前訴訟程序中所為之實體法律關係主張，受其拘束，不得於後訴訟程序中任意翻異(最高法院109年度台上字第201號判決意旨參照)。"
        q_201 = step1_extract_quote(p_201, p_201.index("109年度台上字第201號"))
        res_201 = verify_citation(
            q_201,
            "TPSV-109-台上-201",
            cited_fulltext="原審以：……難認有違禁反言原則，為其判斷基礎。",
            paragraph=p_201,
        )
        self.assertEqual(res_201.citation_type, "doctrine")
        self.assertEqual(res_201.fidelity, "not_found")
        self.assertEqual(res_201.primary_stance, "not_found")

        # 0-3 fact (1): TPHV-114-重上-286 -> TYDM-114-審金訴-1411
        p_1411 = "經李○穎、郭○谷於原法院114年度審金訴字第1411號刑事案件審理中坦認犯三人以上共同犯詐欺取財罪、一般洗錢罪犯行，並經原法院114年度審金訴字第1411號及本院115年度上訴字第514號刑事判決在案"
        ft_1411 = (
            "臺灣桃園地方法院刑事判決114年度審金訴字第1411號被告李冠穎郭俊谷"
            "主文甲○○犯三人以上共同詐欺取財罪，處有期徒刑貳年參月。"
        )
        res_1411 = verify_citation(p_1411, "TYDM-114-審金訴-1411", cited_fulltext=ft_1411, paragraph=p_1411)
        self.assertEqual(res_1411.citation_type, "fact")
        self.assertIsNone(res_1411.fidelity)
        self.assertIsNone(res_1411.attribution)
        self.assertEqual(res_1411.fact_support, "partial")
        self.assertEqual(res_1411.missing_clauses, ["一般洗錢罪"])
        self.assertEqual(res_1411.omitted_text, "被引裁判以代號呈現，姓名未核對")
        self.assertNotEqual(res_1411.primary_stance, "not_found")

        # 0-3 fact (2): TPHV-114-重上-117 -> TPHV-111-上-316
        p_316 = "經本院111年度上字第316號判決應給付唐○雄如附表編號1、2所示之內容……尚有系爭債權未受償。"
        ft_316 = (
            "臺灣高等法院民事判決111年度上字第316號上訴人唐秋雄被上訴人李燦輝"
            "主文二、被上訴人李燦輝應給付上訴人新臺幣捌萬伍仟陸佰參拾捌元。"
        )
        res_316 = verify_citation(p_316, "TPHV-111-上-316", cited_fulltext=ft_316, paragraph=p_316)
        self.assertEqual(res_316.citation_type, "fact")
        self.assertEqual(res_316.fact_support, "supported")
        self.assertEqual(res_316.missing_clauses, [])
        self.assertEqual(res_316.omitted_text, "被引裁判以代號呈現，姓名未核對")
        self.assertEqual(res_316.primary_stance, "aligned")

        # 0-4 record
        p_rec = "調閱臺灣臺北地方法院110年度訴字第100號卷宗，認該事件筆錄、判決書足資佐證。"
        res_rec = verify_citation(p_rec, "TPDV-110-訴-100", cited_fulltext=None, paragraph=p_rec)
        self.assertEqual(res_rec.citation_type, "record")
        self.assertEqual(res_rec.fact_support, "unverified")
        self.assertEqual(res_rec.primary_stance, "unverified")

    def test_item15_attribution_counterexamples_you_not_sc_own(self):
        # Counterexample 1: '又' inside 上訴論旨略以 must NOT be classified as sc_own
        ft_appeal = (
            "三、上訴論旨略以：原審未調查證據，顯有違誤。"
            "又本件契約依民法第71條應屬無效云云，指摘原判決不當。"
        )
        res1 = verify_citation("本件契約依民法第71條應屬無效", "TPSV-999-台上-1", cited_fulltext=ft_appeal)
        self.assertNotEqual(res1.attribution, "sc_own")

        # Counterexample 2: '又' inside 原審……。又……為其判斷之基礎 must NOT be sc_own
        ft_lower = (
            "原審認定系爭土地已有通路。"
            "又本件不構成袋地通行權，為其判斷之基礎。"
        )
        res2 = verify_citation("本件不構成袋地通行權", "TPSV-999-台上-2", cited_fulltext=ft_lower)
        self.assertEqual(res2.attribution, "lower_affirmed")


class FactOutcomeTests(unittest.TestCase):
    first = "TPDM-113-國審訴-1"
    second = "TPHM-114-國審上重訴-4"
    split = ("經本院113年度國審訴字第1號判決判處無期徒刑，"
             "經臺灣高等法院以114年度國審上重訴字第4號判決駁回上訴")

    def test_conviction_and_fatal_abuse_variants(self):
        order = "主文劉○剴成年人故意對兒童犯凌虐致人於死罪，處無期徒刑。"
        for charge in ("凌虐致死", "凌虐兒童致死", "凌虐致人於死"):
            quote = f"劉○剴犯{charge}罪，經刑事判決有罪"
            self.assertEqual(stepF_verify_fact_support(quote, order)[:2], ("supported", []))
            self.assertNotEqual(stepF_verify_fact_support(quote, order.replace("致人於死", ""))[0],
                                "supported")
        self.assertEqual(stepF_verify_fact_support("經判決有罪", "主文上訴駁回。理由原告主張有罪。")[0],
                         "not_supported")

    def test_dismissal_must_match_operative_part(self):
        for quote, order in (("判決駁回其上訴", "上訴駁回"), ("判決駁回原告之訴", "原告之訴駁回")):
            self.assertEqual(stepF_verify_fact_support(quote, "主文" + order)[0], "supported")
        self.assertNotEqual(stepF_verify_fact_support("駁回上訴", "主文原告之訴駁回。理由應駁回上訴。")[0],
                            "supported")

    def test_separate_result_per_docket(self):
        for cid, order in ((self.first, "主文處無期徒刑。"), (self.second, "主文上訴駁回。")):
            res = verify_citation(self.split, cid, cited_fulltext=order)
            self.assertEqual((res.fact_support, res.missing_clauses), ("supported", []))
        self.assertEqual(verify_citation(self.split, self.first, cited_fulltext="主文無罪。").fact_support,
                         "not_supported")
        self.assertEqual(verify_citation(self.split, self.second, cited_fulltext="主文處無期徒刑。").fact_support,
                         "not_supported")

    def test_finality_belongs_to_one_case(self):
        quote = self.split.replace("判處無期徒刑", "判處無期徒刑已確定")
        self.assertEqual(stepF_verify_fact_support(quote, "主文處無期徒刑。", case_id=self.first)[2],
                         "確定與否未查證")
        self.assertIsNone(stepF_verify_fact_support(quote, "主文上訴駁回。", case_id=self.second)[2])

    def test_shared_predicate_and_bracket_boundary(self):
        quote = "劉○萱（經本院113年度國審訴字第1號、臺灣高等法院114年度國審上重訴字第4號刑事判決有罪）另應給付300元"
        for cid in (self.first, self.second):
            result = verify_citation(quote, cid, cited_fulltext="主文劉○萱犯傷害罪，處拘役十日。")
            self.assertEqual(result.fact_support, "supported")
            self.assertEqual(verify_citation(quote, cid, cited_fulltext="主文劉○萱無罪。").fact_support,
                             "not_supported")

    def test_parser_with_parenthetical_dockets(self):
        from fetch_and_parse import extract_citations

        def provider(cid, _):
            return "主文處無期徒刑。" if "113" in cid else "主文上訴駁回。"

        for text in (self.split, "另案（" + self.split + "）"):
            refs = extract_citations(text, "無", "臺灣臺北地方法院", "刑事", provider)
            self.assertEqual([(r["court"], r["factSupport"]) for r in refs],
                             [("臺灣臺北地方法院", "supported"), ("臺灣高等法院", "supported")])

    def test_appeal_dismissal_requires_conviction_evidence(self):
        quote = "經判決有罪"
        text = "主文上訴駁回。理由原判決認被告犯竊盜罪，處有期徒刑一年。"
        self.assertEqual(stepF_verify_fact_support(quote, text)[0], "supported")
        self.assertNotEqual(stepF_verify_fact_support(quote, text.replace("原判決", "起訴書"))[0],
                            "supported")

    def test_ambiguous_and_repeated_dockets(self):
        self.assertEqual(stepF_verify_fact_support(self.split, "主文上訴駁回。")[0], "unverified")
        text = "經本院113年度國審訴字第1號案件審理中坦認犯竊盜罪，並" + self.split
        result = stepF_verify_fact_support(text, "主文上訴駁回。理由經查犯竊盜罪。", case_id=self.second)
        self.assertEqual(result[:2], ("supported", []))

    def test_sentence_and_finality_do_not_leak(self):
        text = self.split.replace("無期徒刑", "有期徒刑三年確定")
        self.assertEqual(stepF_verify_fact_support(text, "主文李○穎犯竊盜罪，處有期徒刑三年。",
                                                 case_id=self.first)[2], "確定與否未查證")
        self.assertEqual(stepF_verify_fact_support(text, "主文上訴駁回。",
                                                 case_id=self.second)[:3], ("supported", [], None))

    def test_findings_resume_after_appeal_arguments(self):
        text = "主文上訴駁回。理由二、上訴意旨略以犯傷害罪。三、新舊法比較：本案被告所犯一般洗錢罪。"
        self.assertEqual(stepF_verify_fact_support("一般洗錢罪", text)[0], "supported")
        self.assertEqual(stepF_verify_fact_support("傷害罪", text)[0], "not_supported")


class FactConflictAndIdentityTests(unittest.TestCase):
    note = "被引裁判以代號呈現，姓名未核對"

    def test_offence_mismatch_overrides_name_and_conviction(self):
        for charge, other in (("凌虐兒童致死", "傷害"), ("過失致死", "竊盜"),
                              ("恐嚇取財", "強制"), ("傷害", "凌虐致人於死")):
            with self.subTest(charge=charge):
                quote = f"劉○萱犯{charge}罪，經判決有罪"
                text = f"主文劉○萱犯{other}罪，處有期徒刑一年。理由經查另案犯{charge}罪。"
                self.assertEqual(stepF_verify_fact_support(quote, text)[0], "not_supported")

    def test_offences_scoped_to_person_and_multiple_counts(self):
        quote = "李○穎犯竊盜罪"
        order = "主文李○穎犯傷害罪。郭○谷犯竊盜罪。"
        self.assertEqual(stepF_verify_fact_support(quote, order)[0], "not_supported")
        self.assertEqual(stepF_verify_fact_support(quote, order.replace("郭○谷", "李○穎"))[0],
                         "supported")

    def test_reversal_before_named_disposition(self):
        for quote in ("判決駁回劉○萱上訴", "經本院判決上訴駁回"):
            for phrase in ("原判決撤銷", "原判決全部撤銷", "原判決廢棄"):
                with self.subTest(quote=quote, phrase=phrase):
                    result = verify_citation(quote, "X", cited_fulltext=f"主文{phrase}。劉○萱無罪。")
                    self.assertEqual(result.fact_support, "not_supported")
                    self.assertEqual(result.source_location, "主文")

    def test_partial_reversal_not_total(self):
        for phrase in ("原判決關於刑之部分撤銷", "原判決一部撤銷。其餘上訴駁回"):
            text = f"主文{phrase}。劉○萱處有期徒刑一年。"
            self.assertEqual(stepF_verify_fact_support("判決駁回劉○萱上訴", text)[0], "partial")

    def test_codes_are_not_a_name_mapping(self):
        for header in ("被告李○穎郭○谷", "被告郭○谷李○穎", ""):
            result = stepF_verify_fact_support("李○穎犯竊盜罪", header + "主文甲○○犯竊盜罪。")
            self.assertEqual(result[:3], ("supported", [], self.note))
        self.assertEqual(stepF_verify_fact_support("李○穎", "主文甲○○無罪。")[:3],
                         ("unverified", [], self.note))

    def test_codes_preserve_other_missing_elements_and_notes(self):
        quote = "經判決確定，李○穎應給付300元"
        text = "主文甲○○應給付200元。"
        status, missing, note, _ = stepF_verify_fact_support(quote, text)
        self.assertEqual((status, missing), ("partial", ["300元"]))
        self.assertIn(self.note, note)
        self.assertIn("確定與否未查證", note)
        self.assertEqual(stepF_verify_fact_support("李○穎犯竊盜罪", "主文甲○○無罪。")[0],
                         "not_supported")

    def test_unrelated_real_names_and_header_codes_do_not_excuse_mismatch(self):
        text = "被告甲○○ 主文郭○谷犯竊盜罪。"
        self.assertEqual(stepF_verify_fact_support("李○穎犯竊盜罪", text)[:3],
                         ("partial", ["李○穎"], None))
        self.assertEqual(stepF_verify_fact_support("郭○谷犯竊盜罪", text)[:3],
                         ("supported", [], None))

    def test_anonymised_witness_does_not_replace_a_named_defendant(self):
        text = "主文郭○谷犯竊盜罪。理由經查，證人甲○○證述。"
        self.assertEqual(stepF_verify_fact_support("李○穎犯竊盜罪", text)[:3],
                         ("partial", ["李○穎"], None))

    def test_coded_conflict_keeps_precedence_and_warning(self):
        status, missing, note, _ = stepF_verify_fact_support("李○穎犯傷害罪", "主文甲○○犯過失傷害罪。")
        self.assertEqual((status, missing), ("not_supported", []))
        self.assertIn(self.note, note)
        self.assertIn("主文結果與引文相反", note)


if __name__ == "__main__":
    unittest.main()
