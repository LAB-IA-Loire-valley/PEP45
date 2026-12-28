import shutil
from io import BytesIO

import pytest
from docx import Document
from pdf_samples import build_pdf
from PIL import Image, ImageDraw
from pypdfium2 import PdfDocument

from src.adapters.pdf.ocr import recognize_pdf_page
from src.adapters.review.document import Review, render_document
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceBox, SourceSpan
from src.domain.profiles import ProfileSettings


def test_native_color_range_survives_inside_a_word_and_keeps_its_text(profile_settings):
    pdf = build_pdf(
        b"BT /F1 14 Tf 40 310 Td (pa) Tj 1 0 0 rg (pa) Tj 0 g ( aime.) Tj ET"
    )
    with PdfDocument(pdf) as raw:
        page = recognize_pdf_page(raw, 1, positioned=True)
    profile = ProfileSettings(
        **profile_settings, reading_aids={"preserve_source": True}
    )
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], profile)))
    line = doc.paragraphs[0]
    assert line.text == "papa aime."
    assert [(r.text, str(r.font.color.rgb)) for r in line.runs if r.font.color.rgb] == [
        ("pa", "FF0000")
    ]


def test_native_line_keeps_small_letter_and_punctuation_on_their_baseline(
    profile_settings,
):
    pdf = build_pdf(
        b"BT /F1 16 Tf 30 310 Td (\225 J'ajoute un ) Tj /F1 9 Tf (e) Tj /F1 5 Tf (.) Tj ET"
    )
    with PdfDocument(pdf) as raw:
        page = recognize_pdf_page(raw, 1, positioned=True)
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [page], ProfileSettings(**profile_settings)
            )
        )
    )
    assert [p.text for p in doc.paragraphs] == ["• J'ajoute un e."]


def test_fusion_orders_small_ink_fragments_with_the_main_line():
    from src.adapters.exercises.structure import _phrase

    words = [
        OcrWord("•", False, SourceBox(541, 1574, 557, 1590)),
        OcrWord("e", False, SourceBox(1854, 1572, 1876, 1599)),
        OcrWord(
            "Pour former le féminin des noms, en général, j’ajoute un",
            False,
            SourceBox(563, 1562, 1836, 1611),
        ),
        OcrWord(".", False, SourceBox(1883, 1595, 1889, 1599)),
    ]
    expected = "• Pour former le féminin des noms, en général, j’ajoute un e."
    assert _phrase(words, expected) == expected


def test_fluency_counters_in_the_gutter_do_not_become_body_text():
    from src.adapters.exercises.structure import fuse_native
    from src.adapters.pdf.pdf_native import NativeLayer

    image = BytesIO()
    Image.new("RGB", (700, 800), "white").save(image, "PNG")
    lines = tuple(
        (
            OcrWord(str(n), False, SourceBox(55, y, 65, y + 10)),
            OcrWord(text, False, SourceBox(110, y - 4, 540, y + 14)),
        )
        for n, y, text in [
            (18, 180, "Le premier paragraphe."),
            (34, 210, "Préviens un adulte."),
            (44, 240, "Compose le 15 ou le 112."),
            (52, 270, "Tu peux aussi appeler le 18."),
        ]
    )
    heading = OcrParagraph(
        (OcrWord("Lecture par niveau", False, SourceBox(110, 30, 240, 50)),),
        label="PageHeader",
    )
    reading = OcrParagraph(
        (
            OcrWord(
                "Le premier paragraphe. Préviens un adulte. Compose le 15 ou le 112. Tu peux aussi appeler le 18.",
                False,
                SourceBox(106, 170, 550, 291),
            ),
        ),
        label="Text",
    )
    page = fuse_native(
        OcrPage(1, lines),
        OcrPage(1, (), paragraphs=(heading, reading)),
        NativeLayer(lines, ()),
        image.getvalue(),
        560,
    )
    text = [
        " ".join(w.text for w in p.words)
        for p in page.paragraphs
        if isinstance(p, OcrParagraph)
    ]
    assert text == ["Lecture par niveau", reading.words[0].text]


def test_source_script_range_keeps_its_family_and_neighboring_word_gets_its_aid(
    profile_settings,
):
    words = (
        OcrWord(
            "Écris papa",
            False,
            source_spans=(SourceSpan(6, 10, family="Cursive standard"),),
        ),
    )
    profile = ProfileSettings(
        **profile_settings,
        preserve_script=True,
        uppercase=True,
        reading_aids={"color_mode": "words", "palette": ["AA0000"]},
    )
    doc = Document(
        BytesIO(WordFormatter().format_text_pages([OcrPage(1, (words,))], profile))
    )
    paragraph = doc.paragraphs[0]
    assert paragraph.text == "Écris papa"
    script = next(run for run in paragraph.runs if run.text == "papa")
    assert (
        script.font.name == "Cursive standard"
        and script.font.all_caps is None
        and script.font.color.rgb is None
    )
    assert str(paragraph.runs[0].font.color.rgb) == "AA0000"


def test_recognizes_the_script_face_used_by_florence_even_in_its_pdf_postscript_name():
    from src.adapters.reading.source_reading import script_family

    assert script_family("Acceseditionsscript-Normal")
    assert script_family("Acceseditionsscript-Bold")
    assert script_family("Gilroy-Bold") is None


def test_review_correction_moves_unchanged_source_color_and_flags_deleted_color(
    tmp_path,
):
    review = Review(tmp_path / "adaptation.docx")
    original = OcrWord(
        "Un bateau rouge.",
        False,
        source_spans=(SourceSpan(3, 9, "FF0000"), SourceSpan(10, 15, "1100FF")),
    )
    review.store_page(1, OcrPage(1, (), paragraphs=(OcrParagraph((original,)),)))
    page = review.read_page({"changes": {"1": {"0": "Voici un bateau bleu."}}}, 1)
    assert page.paragraphs[0].words[0].source_spans == (SourceSpan(9, 15, "FF0000"),)
    assert any("Codes couleur" in message for message in page.alerts)


def test_scan_accepts_uniform_ink_and_flags_a_mixed_ink_block():
    from src.adapters.reading.source_reading import read_raster_styles

    image = Image.new("RGB", (130, 45), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, 20, 20), fill="#BB0033")
    draw.rectangle((55, 8, 67, 20), fill="#BB0033")
    draw.rectangle((77, 8, 89, 20), fill="black")
    data = BytesIO()
    image.save(data, "PNG")
    one = OcrWord("pa", False, SourceBox(2, 2, 40, 35))
    mixed = OcrWord("papa", False, SourceBox(44, 2, 115, 35))
    page = read_raster_styles(OcrPage(1, ((one,), (mixed,))), data.getvalue())
    assert page.lines[0][0].source_spans == (
        SourceSpan(0, 2, "BB0033", origin="raster"),
    )
    assert not page.lines[1][0].source_spans
    assert any("Codes couleur" in message for message in page.alerts)


@pytest.mark.parametrize("text", ["photo", "photo."])
def test_terminal_arc_keeps_the_source_destination(
    tmp_path, profile_settings, monkeypatch, text
):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les signets rendus.")
    from src.adapters.reading import reading_aids

    monkeypatch.setattr(
        reading_aids, "analyze_batch", lambda _: {"photo": {"syllables": ["pho", "to"]}}
    )
    profile = ProfileSettings(**profile_settings, reading_aids={"arcs": True})
    path = tmp_path / "lecture.docx"
    path.write_bytes(
        WordFormatter().format_text_pages(
            [OcrPage(10, ((OcrWord(text, False),),))], profile
        )
    )
    source_pages = {}
    pages, _ = render_document(path, profile.font, arcs=True, source_pages=source_pages)
    assert pages and source_pages == {10: [1]}
