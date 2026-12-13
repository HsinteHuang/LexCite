#!/usr/bin/env python3
"""
Regression test suite for Citation_Verify_Rules.md (8 verification samples from TNHV-113-上-127).

Run with:
  python3 -m unittest scripts/tests/test_verify_citations.py
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from verify_citations import step1_extract_quote, verify_citation  # noqa: E402


# Minimal structural excerpt fixtures (never store full court judgments)
FIXTURE_TEXTS = {
    "TPSV-107-台上-1445": (
        "理由：上訴人對原審判決提起上訴，未具體表明原判決違背法令之處，其上訴自非合法。"
        "末查，若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，此際，法院即應受當事人聲明之拘束，附此敘明。"
    ),
    "TPSV-105-台上-187": (
        "原審以：民法第七百八十七條規定之袋地通行權，其目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之。"
        "為其心證之所由得，經核於法並無違誤。上訴論旨猶執陳詞指摘原判決不當，求予廢棄，非有理由。"
    ),
    "TPSV-95-台上-2653": (
        "原審係以：兩造系爭土地位置如附圖所示，為其判斷之基礎，經核於法洵無違背。"
        "按民法第七百八十七條所定之袋地通行權，係為調和相鄰土地關係而設，如僅為求與公路有最近之聯絡或便利之通行，而鄰地已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地。"
    ),
    "TPSV-83-台上-1606": (
        "原審以：系爭土地已有既成巷道對外聯絡，為其判斷之基礎。"
        "按鄰地通行權之目的既不在解決土地之建築問題，自不能僅以建築法或建築技術上之規定為立論之基礎，並應限於必要程度，選擇鄰地損害最少之處所為之；故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地。"
    ),
    "TPSV-109-台上-2488": (
        "四、本院之判斷："
        "又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題，非在當然使袋地所有人得以最大利益使用土地，法院適用上開規定，應秉持周圍地損害最少原則，斟酌袋地之位置、地勢、面積、用途、社會環境變化等因素，比較衡量袋地及周圍地所有人雙方之利益及損害，綜合判斷可供通行之處所及方法，始符袋地通行權之本旨。"
    ),
    "TPSV-109-台上-718": (
        "原審以：系爭土地現況足供通行，為其判斷之基礎。"
        "再按民法物權編規定鄰地通行權之功能，旨在解決與公路無適宜聯絡袋地之通行問題，其目的乃為調和土地之相鄰關係，使土地與公路有適宜之聯絡，得為通常之使用，而所謂通常使用，係指在通常之情形下，一般人車得以進出並聯絡至公路而言，並不在解決建築設計施工編第五章特定建築物之興建規劃或通行問題。"
    ),
    "TPSV-111-台上-77": (
        "四、本院之判斷："
        "復按建築技術規則等法規命令（如建築技術規則建築設計施工編第2條第1項、第118條規定），雖係法官於個案酌定開設道路通行方案時之重要參考，然僅為規範辦理該行政事項之當事人及受理之行政機關，周圍地所有人並非辦理該行政事項之當事人，尚不受拘束。"
        "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡加以審酌，方屬適法。"
    ),
    "TPSV-110-台上-2771": (
        "四、本院之判斷："
        "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡加以審酌，方屬適法。"
    ),
}


def fixture_provider(case_id: str, _fjud_id: str | None = None) -> str | None:
    return FIXTURE_TEXTS.get(case_id)


class TestVerifyCitations(unittest.TestCase):
    def test_107_1445_partial_obiter(self):
        para = (
            "按民法第779條第4項之立法理由係為解決排水問題，屬形成之訴。"
            "惟若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，此際，法院即應受當事人聲明之拘束（最高法院107年度台上字第1445號民事裁定意旨參照）。"
        )
        res = verify_citation(para, "TPSV-107-台上-1445", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "partial")
        self.assertEqual(res.attribution, "obiter")
        self.assertEqual(res.primary_stance, "partial")
        self.assertEqual(res.secondary_label, "附帶說明")
        self.assertTrue(any("立法理由" in c for c in res.missing_clauses))

    def test_parallel_105_187_and_95_2653_and_83_1606(self):
        para = (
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
        self.assertEqual(r83.fidelity, "full")
        self.assertEqual(r83.attribution, "sc_own")
        self.assertEqual(r83.primary_stance, "aligned")
        self.assertIsNone(r83.secondary_label)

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

    def test_109_718_full_sc_own(self):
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

    def test_111_77_and_110_2771_full_sc_own(self):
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

        quote_2771 = (
            "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。"
            "申言之，法官仍應依個案之具體情況，為雙方利益與損害之權衡加以審酌，方屬適法"
        )
        r2771 = verify_citation(quote_2771, "TPSV-110-台上-2771", fulltext_provider=fixture_provider)
        self.assertEqual(r2771.fidelity, "full")
        self.assertEqual(r2771.attribution, "sc_own")
        self.assertEqual(r2771.primary_stance, "aligned")

    def test_unverified_never_defaults_to_aligned(self):
        res = verify_citation("任意引文句子", "TPSV-999-台上-9999", fulltext_provider=fixture_provider)
        self.assertEqual(res.fidelity, "unverified")
        self.assertEqual(res.primary_stance, "unverified")


if __name__ == "__main__":
    unittest.main()
