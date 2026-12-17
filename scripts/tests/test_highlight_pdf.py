import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

try:
    import highlight_pdf
except ImportError:  # pymupdf missing
    highlight_pdf = None


class _Page:
    def __init__(self, text):
        self._text = text

    def get_text(self, kind="text"):
        return self._text


class _Doc(list):
    name = "fake.pdf"


@unittest.skipIf(highlight_pdf is None, "pymupdf not installed")
class ExtractRedactNamesTests(unittest.TestCase):
    def names(self, text):
        highlight_pdf._AUTO_REDACT_CACHE.clear()
        return highlight_pdf.extract_redact_names_from_doc(_Doc([_Page(text)]))

    def test_common_words_after_defendant_are_not_names(self):
        # KSHM-115-交上易-52: these were masked as "之○為", "之○白", "犯○".
        text = (
            "被　　　告　吳○龍\n主　文\n"
            "本件員警攔停被告之行為，違反規定。按被告之自白，不得作為唯一證據。"
            "原審認本件不能證明被告犯罪，因而為無罪之諭知。被告檢測，結果如下。"
        )
        found = self.names(text)
        for word in ("之行為", "之自白", "犯罪", "檢測"):
            self.assertNotIn(word, found)

    def test_party_names_still_found(self):
        text = "被　　　告　王大明\n主　文\n證人李小華於審理中證稱，被告張三豐，並未肇事。"
        found = self.names(text)
        for name in ("王大明", "李小華", "張三豐"):
            self.assertIn(name, found)


if __name__ == "__main__":
    unittest.main()
