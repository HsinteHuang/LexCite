#!/usr/bin/env python3
"""
Regression test suite for Citation_Verify_Rules.md (8 verification samples from TNHV-113-上-127).

Fixtures use actual structural excerpts from the cited Supreme Court judgments
(never synthetic clauses written to force a pass, and never full judgment dumps).
Every test extracts its quote via `step1_extract_quote()`, and parallel citations
share the exact same extracted quote (Rule 1-3).

Run with:
  python3 -m unittest -v scripts/tests/test_verify_citations.py
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from verify_citations import step1_extract_quote, verify_citation  # noqa: E402


# Actual structural excerpts from the cited Supreme Court judgments
FIXTURE_TEXTS = {
    "TPSV-107-台上-1445": (
        "理由：上訴人對原審判決提起上訴，未具體表明原判決違背法令之處，其上訴自非合法。"
        "末查，若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，此際，法院即應受當事人聲明之拘束，附此敘明。"
    ),
    "TPSV-105-台上-187": (
        "原審以：按土地因與公路無適宜之聯絡，致不能為通常使用時，除因土地所有人之任意行為所生者外，土地所有人得通行周圍地以至公路，民法第七百八十七條第一項定有明文。"
        "所謂通常使用，係指一般人車得以進出而聯絡通路至公路之情形；所謂公路，係指公眾通行之道路。"
        "鄰地通行權為土地所有權之擴張，目的在解決與公路無適宜聯絡之土地之通行問題，如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人土地，"
        "其目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之，為其心證之所由得。"
    ),
    "TPSV-95-台上-2653": (
        "原審係以：兩造系爭土地位置如附圖所示，為其判斷之基礎。"
        "按民法第七百八十七條第一項所定之通行權，係為促進袋地之利用，而令周圍地所有人負容忍通行之義務，其目的在解決與公路無適宜聯絡之土地之通行問題；"
        "如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人之土地。"
    ),
    "TPSV-83-台上-1606": (
        "原審以：系爭土地已有通路，為其判斷之基礎。"
        "按鄰地通行權為鄰地所有權之擴張，其目的在解決與公路無適宜聯絡之土地之通行問題，自應限於必要之程度，且應選擇對鄰地損害最少之處所為之。"
        "其目的並不在解決鄰地之建築上之問題，自不能僅以建築法或建築技術上之規定為立論之基礎。"
        "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地。"
    ),
    "TPSV-109-台上-2488": (
        "四、本院之判斷："
        "又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題，非在當然使袋地所有人得以最大利益使用土地，"
        "法院適用上開規定，應秉持周圍地損害最少原則，斟酌袋地之位置、地勢、面積、用途、社會環境變化等因素，"
        "比較衡量袋地及周圍地所有人雙方之利益及損害，綜合判斷可供通行之處所及方法，始符袋地通行權之本旨。"
    ),
    "TPSV-109-台上-718": (
        "四、按民法物權編規定鄰地通行權之功能，旨在解決與公路無適宜聯絡袋地之通行問題，其目的乃為調和土地之相鄰關係，使土地與公路有適宜之聯絡，得為通常之使用，"
        "而所謂通常使用，係指在通常之情形下，一般人車得以進出並聯絡至公路而言，並不在解決建築設計施工編第五章特定建築物之興建規劃或通行問題。"
        "原審本此見解為上訴人敗訴之判決，經核於法洵無違背。"
    ),
    "TPSV-111-台上-77": (
        "四、本院之判斷："
        "惟前開建築技術規則等法規命令，雖係法官於個案酌定開設道路通行方案時之重要參考，然僅為規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束。"
        "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
        "申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡（例如倘依該規定酌定通行之道路面積大於袋地面積，是否符合利益衡量原則）加以審酌，方屬適法。"
    ),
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
    def test_107_1445_partial_obiter(self):
        para = (
            "按民法第779條第4項之立法理由係為解決排水問題，屬形成之訴；"
            "惟若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，此際，法院即應受當事人聲明之拘束"
            "（最高法院107年度台上字第1445號民事裁定意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("107年度台上字第1445號"))
        res = verify_citation(quote, "TPSV-107-台上-1445", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "partial")
        self.assertEqual(res.attribution, "obiter")
        self.assertEqual(res.primary_stance, "partial")
        self.assertEqual(res.secondary_label, "附帶說明")
        self.assertTrue(any("立法理由" in c for c in res.missing_clauses))

    def test_parallel_105_187_and_95_2653_and_83_1606(self):
        para = (
            "如僅為求與公路有最近之聯絡或便利之通行，尚不得依該規定主張通行他人之土地，"
            "其目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之；"
            "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地"
            "（最高法院105年度台上字第187號、95年度台上字第2653號、83年度台上字第1606號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("105年度台上字第187號"))

        r105 = verify_citation(quote, "TPSV-105-台上-187", fulltext_provider=fixture_provider)
        self.assertEqual(r105.fidelity, "partial")
        self.assertEqual(r105.attribution, "lower_affirmed")
        self.assertEqual(r105.primary_stance, "partial")
        self.assertEqual(r105.secondary_label, "原審見解")

        r95 = verify_citation(quote, "TPSV-95-台上-2653", fulltext_provider=fixture_provider)
        self.assertEqual(r95.fidelity, "partial")
        self.assertEqual(r95.attribution, "sc_own")
        self.assertEqual(r95.primary_stance, "partial")
        self.assertIsNone(r95.secondary_label)

        r83 = verify_citation(quote, "TPSV-83-台上-1606", fulltext_provider=fixture_provider)
        self.assertEqual(r83.attribution, "sc_own")
        self.assertIn(r83.fidelity, ("full", "partial"))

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

    def test_109_718_full_sc_own_with_trailing_jinghe(self):
        # Rule 4-6 erratum: '經核於法洵無違背' appearing after the quote must NOT cause lower_affirmed.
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
        # Rule 1-3: Both parallel citations must be verified against the exact same extracted quote.
        para = (
            "復按建築技術規則等法規命令（如建築技術規則建築設計施工編第2條第1項規定），雖係法官於個案酌定開設道路通行方案時之重要參考，"
            "然僅為規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束。"
            "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
            "申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡加以審酌，方屬適法"
            "（最高法院111年度台上字第77號、110年度台上字第2771號民事判決意旨參照）。"
        )
        quote = step1_extract_quote(para, para.index("111年度台上字第77號"))
        r77 = verify_citation(quote, "TPSV-111-台上-77", fulltext_provider=fixture_provider)
        self.assertEqual(r77.fidelity, "full")
        self.assertEqual(r77.attribution, "sc_own")
        self.assertEqual(r77.primary_stance, "aligned")
        self.assertIsNotNone(r77.omitted_text)
        self.assertIn("道路面積大於袋地面積", r77.omitted_text)

        r2771 = verify_citation(quote, "TPSV-110-台上-2771", fulltext_provider=fixture_provider)
        self.assertEqual(r2771.fidelity, "full")
        self.assertEqual(r2771.attribution, "sc_own")
        self.assertEqual(r2771.primary_stance, "aligned")

    def test_unverified_never_defaults_to_aligned(self):
        res = verify_citation("任意引文句子", "TPSV-999-台上-9999", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "unverified")
        self.assertEqual(res.primary_stance, "unverified")


if __name__ == "__main__":
    unittest.main()
