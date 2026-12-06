"""Display translation must preserve source facts and fail closed."""
import copy
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

from lexflow.exports import export_docx, export_pdf
from lexflow.llm import BaseLLM, LLMResult
from lexflow.presentation import (CJK, ENGLISH_DEMO, EnglishPresenter, TranslationError,
                                 normalize_article_numbers, normalize_display_numbers)
from lexflow.ui_text import TEXT, ui


class TranslatorStub(BaseLLM):
    enabled = True

    def __init__(self, mode="valid"):
        self.mode = mode
        self.calls = 0

    def complete(self, messages, **kwargs):
        self.calls += 1
        items = json.loads(messages[-1]["content"])["items"]
        translated = ["Translated: " + " ".join(re.findall(r"__LF_KEEP_\d+__", s)) for s in items]
        if self.mode == "drop":
            translated = ["An amount."] * len(items)
        elif self.mode == "chinese":
            translated = ["未翻译"] * len(items)
        elif self.mode == "invent":
            translated = [s + " 999" for s in translated]
        elif self.mode == "truncated":
            translated = []
        return LLMResult(text=json.dumps({"items": translated}), ok=True, model="stub")


class TestEnglishPresentation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ui.sqlite"

    def test_numbers_dates_urls_and_original_values_are_preserved(self):
        llm = TranslatorStub()
        source = {"facts": [{"value": "2022-08-01", "salary": 15000}],
                  "summary": "入职日2022-08-01，工资15,000，依据https://example.org/law/87"}
        before = copy.deepcopy(source)
        presenter = EnglishPresenter(self.path, llm)
        translated = presenter.value(source)
        self.assertEqual(source, before)
        self.assertEqual(translated["facts"], source["facts"])
        for value in ("2022-08-01", "15,000", "https://example.org/law/87"):
            self.assertIn(value, translated["summary"])
        self.assertFalse(CJK.search(json.dumps(translated, ensure_ascii=False)))
        self.assertEqual(EnglishPresenter(self.path, llm).value(source), translated)
        self.assertEqual(llm.calls, 1)

    def test_incomplete_or_changed_translations_are_not_cached(self):
        source = "赔偿金额15000元"
        for mode in ("drop", "chinese", "invent", "truncated"):
            with self.subTest(mode=mode):
                llm = TranslatorStub(mode)
                presenter = EnglishPresenter(self.path, llm)
                with self.assertRaises(TranslationError):
                    presenter.text(source)
                with self.assertRaises(TranslationError):
                    presenter.text(source)
                self.assertEqual(llm.calls, 2)

    def test_reviewed_messages_work_without_a_model(self):
        presenter = EnglishPresenter(self.path, BaseLLM())
        for en, zh in ENGLISH_DEMO:
            self.assertEqual(presenter.text(zh), en)
        with self.assertRaises(TranslationError):
            presenter.text("需要动态翻译的分析")

    def test_chinese_source_url_is_equivalently_encoded(self):
        presenter = EnglishPresenter(self.path, TranslatorStub())
        for source_url in ("https://example.org/社会法/劳动合同法",
                           "https://example.org/司法解释/解释（一）(2020-12-29).md"):
            translated = presenter.text("[来源](" + source_url + ")")
            self.assertFalse(CJK.search(translated))
            self.assertIn(source_url, unquote(translated))

    def test_chinese_article_numbers_are_preserved_as_numeric_references(self):
        self.assertEqual(normalize_article_numbers("第三十九条、第四十条、第八十七条、第两条"),
                         "Article 39、Article 40、Article 87、第两条")
        translated = EnglishPresenter(self.path, TranslatorStub()).text("依据第一百零五条")
        self.assertIn("105", translated)

    def test_chinese_dates_and_currency_use_equivalent_notation(self):
        source = "2026年3月15日，12万元，3.25万元，2026年2月30日"
        self.assertEqual(normalize_display_numbers(source),
                         "2026-03-15，120,000 yuan，32,500 yuan，2026年2月30日")
        url = "https://example.org/第八十七条/2026年3月15日"
        self.assertEqual(normalize_display_numbers(url), url)

    def test_ui_text_has_english_translations_and_chinese_roundtrip(self):
        for zh, en in TEXT.items():
            self.assertFalse(CJK.search(en), zh)
            self.assertEqual(ui(zh, "zh"), zh)
            self.assertEqual(ui(zh, "en"), en)

    def test_english_exports_do_not_add_chinese_page_labels(self):
        try:
            from docx import Document
        except ImportError:  # optional export dependency
            self.skipTest("python-docx is not installed")
        text = "# Legal opinion\n\nEmployment start date: 2022-08-01.\nSalary: CNY 15,000."
        doc = Document(io.BytesIO(export_docx(text, language="en")))
        footer = " ".join(p.text for p in doc.sections[0].footer.paragraphs)
        self.assertIn("Page", footer)
        self.assertFalse(CJK.search(footer))
        try:
            pdf = export_pdf(text, language="en")
        except ImportError:  # optional export dependency
            self.skipTest("reportlab is not installed")
        self.assertTrue(pdf.startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
