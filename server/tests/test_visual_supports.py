from dataclasses import replace
from io import BytesIO

from docx import Document
from docx.shared import Pt
from pdf_samples import build_pdf
from PIL import Image

from src.adapters.ai.surya_reader import parse_surya_page
from src.adapters.exercises.structure import fuse_native
from src.adapters.pdf.ocr import open_pdf_ocr
from src.adapters.pdf.pdf_native import NativeLayer
from src.adapters.word.formatter import WordFormatter
from src.adapters.word.word_layout import content_width
from src.domain.ocr import (
    Exercise,
    OcrPage,
    OcrParagraph,
    OcrWord,
    SourceBox,
    SourceFigure,
)
from src.domain.profiles import ProfileSettings


def _worksheet(*, framed):
    frames = b"20 330 105 46 re S 135 330 80 46 re S" if framed else b""
    return build_pdf(
        frames
        + b"""
    1 0 0 rg 25 340 30 25 re f
    0 1 0 rg 140 340 25 25 re f
    0 0 1 rg 295 310 70 70 re f
    0 0 0 rg BT /F1 14 Tf 62 350 Td (ph ph) Tj ET
    BT /F1 14 Tf 179 350 Td (f) Tj ET
    BT /F1 12 Tf 25 315 Td (1. Relie chaque mot.) Tj ET
    BT /F1 12 Tf 25 285 Td (Un phare) Tj ET
    """
    )


def _reader(image, number, width):
    blocks = [
        ("Picture", [25, 35, 55, 60], ""),
        ("Text", [60, 33, 115, 59], "ph ph"),
        ("Picture", [140, 35, 165, 60], ""),
        ("Text", [175, 33, 200, 59], "f"),
        ("Picture", [295, 20, 365, 90], ""),
        ("Text", [20, 72, 175, 90], "1. Relie chaque mot."),
        ("Text", [20, 100, 110, 125], "Un phare"),
    ]
    return parse_surya_page(
        image,
        {
            "image_bbox": [0, 0, 400, 400],
            "blocks": [dict(label=k, bbox=b, html=t) for k, b, t in blocks],
        },
        page_number=number,
        width_points=width,
    )


def _adapt(profile_settings, *, framed):
    with open_pdf_ocr(_worksheet(framed=framed), read_surya=_reader) as recognize:
        page = recognize(1)
    settings = ProfileSettings(**profile_settings, page_layout="landscape")
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], settings)))
    return page, doc


def test_framed_reading_support_stays_together_above_the_instruction(profile_settings):
    page, doc = _adapt(profile_settings, framed=True)
    assert [p.text for p in doc.paragraphs] == ["", "1. Relie chaque mot.", "Un phare"]
    assert doc.paragraphs[0].paragraph_format.keep_with_next
    assert any("encadré" in alert.lower() for alert in page.alerts)
    figure = page.paragraphs[0]
    with Image.open(BytesIO(figure.png)) as image:
        assert image.width > 4 * image.height
        assert image.getpixel((image.width // 8, image.height // 2))[0] == 255
        assert image.getpixel((image.width * 9 // 10, image.height // 2))[2] == 255
        assert image.getpixel((image.width // 4, image.height * 9 // 10)) == (
            255,
            255,
            255,
        )


def test_separate_labels_stay_editable_next_to_their_pictures(profile_settings):
    _, doc = _adapt(profile_settings, framed=False)
    assert len(doc.paragraphs) == 3
    assert len(doc.paragraphs[0]._p.xpath(".//w:drawing")) == 3
    assert doc.paragraphs[0].text.split() == ["ph", "ph", "f"]
    assert doc.paragraphs[1].text == "1. Relie chaque mot."


def test_illustrated_line_leaves_space_for_editable_labels_in_a_column(
    profile_settings,
):
    page, _ = _adapt(profile_settings, framed=False)
    page = replace(
        page,
        paragraphs=tuple(
            replace(b, width_points=b.width_points * 2)
            if isinstance(b, SourceFigure)
            else b
            for b in page.paragraphs
        ),
    )
    settings = ProfileSettings(
        **{**profile_settings, "font_size": 36}, page_layout="double_a5"
    )
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], settings)))
    assert sum(shape.width for shape in doc.inline_shapes) + Pt(130) < content_width(
        doc.sections[0]
    )
    assert doc.paragraphs[0].text.split() == ["ph", "ph", "f"]


def test_exercise_keeps_its_picture_labels_in_source_order(profile_settings):
    page, _ = _adapt(profile_settings, framed=False)
    instruction = OcrParagraph(
        (OcrWord("1. Observe.", False, SourceBox(40, 50, 450, 110)),), "instruction"
    )
    caption = OcrParagraph(
        (OcrWord("le phare", False, SourceBox(350, 150, 500, 220)),), "caption"
    )
    picture = page.paragraphs[0]
    task = OcrPage(
        1,
        (),
        paragraphs=(instruction, caption, picture),
        exercises=(Exercise(0, 3, SourceBox(40, 50, 500, 260), 1),),
    )
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [task], ProfileSettings(**profile_settings)
            )
        )
    )
    assert len(doc.paragraphs) == 2
    assert doc.paragraphs[1].text.strip() == "le phare"
    assert doc.paragraphs[1].runs[0]._r.xpath(".//w:drawing")


def test_unassigned_pictogram_does_not_create_a_letter_in_the_word_document():
    image = BytesIO()
    Image.new("RGB", (400, 400), "white").save(image, "PNG")
    letter = OcrWord("Q", False, SourceBox(10, 10, 30, 30))
    symbol = OcrWord("Q", False, SourceBox(10, 100, 30, 120))
    native = NativeLayer(((letter,), (symbol,)), (), symbols=(symbol.box,))
    layout = OcrPage(1, (), paragraphs=(OcrParagraph((letter,)),))
    page = fuse_native(layout, layout, native, image.getvalue(), 400)
    assert [w.text for block in page.paragraphs for w in block.words] == ["Q"]
    assert page.needs_layout_review
    assert any("pictogramme" in alert.lower() for alert in page.alerts)
