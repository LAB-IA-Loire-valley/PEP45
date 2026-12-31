import json
import shutil
from copy import deepcopy
from io import BytesIO

import pytest
from docx import Document
from PIL import Image, ImageDraw

from src.adapters.exercises.exercise_review import check_exercises
from src.adapters.exercises.structure import fuse_native
from src.adapters.pdf.pdf_native import NativeLayer
from src.adapters.pdf.pdf_workspaces import check_workspaces
from src.adapters.review.document import Review, render_document
from src.adapters.word.formatter import InvalidDocument, WordFormatter
from src.domain.ocr import (
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceBox,
    SourceFigure,
)
from src.domain.profiles import ProfileSettings


def word(text, *xy):
    return OcrWord(text, False, SourceBox(*xy))


def grid(draw, x, y, width=140):
    for line in range(7):
        draw.line((x, y + line * 8, x + width, y + line * 8), fill="blue", width=2)
    for column in range(0, width + 1, 28):
        draw.line((x + column, y - 4, x + column, y + 52), fill="grey", width=2)


def build(raster, blocks, words, paths=()):
    raw = BytesIO()
    raster.save(raw, "PNG")
    layout = OcrPage(1, (), paragraphs=tuple(blocks))
    page = fuse_native(
        layout,
        layout,
        NativeLayer(tuple((w,) for w in words), (), paths),
        raw.getvalue(),
        500,
    )
    settings = ProfileSettings(
        name="Lecture", font="DejaVu Sans", font_size=20, bold=False, line_spacing=1.5
    )
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], settings)))
    return page, doc


def sentence():
    raster = Image.new("RGB", (800, 450), "white")
    draw = ImageDraw.Draw(raster)
    grid(draw, 120, 110)
    grid(draw, 360, 110)
    instruction = word("Complète la phrase.", 10, 10, 380, 40)
    words = [
        word("La", 30, 120, 80, 146),
        word("et le", 270, 120, 350, 146),
        word("sont là.", 540, 120, 710, 146),
    ]
    blocks = [
        OcrParagraph((instruction,)),
        OcrParagraph((word("La et le sont là.", 20, 95, 750, 180),)),
    ]
    return build(raster, blocks, [instruction, *words])


def test_grids_are_kept_inside_the_sentence_in_their_original_order():
    page, doc = sentence()
    assert len(doc.inline_shapes) == 2
    runs = doc.paragraphs[1]._p.xpath("./w:r")
    assert [
        "".join(r.xpath("./w:t/text()")) or "grille"
        for r in runs
        if r.xpath("./w:drawing") or "".join(r.xpath("./w:t/text()")).strip()
    ] == ["La", "grille", "et le", "grille", "sont là."]
    assert len(page.exercises) == 1


def test_revising_the_text_preserves_each_grid_and_refuses_a_missing_grid(tmp_path):
    page, _ = sentence()
    review = Review(tmp_path / "test.docx")
    review.store_page(1, page)
    state = {"changes": {"1": {"1": "La ________ ou le ________ sont là."}}}
    edited = review.read_page(state, 1)
    words = edited.paragraphs[1].words
    assert [w.text for w in words] == [
        "La",
        "________",
        "ou le",
        "________",
        "sont là.",
    ]
    assert [w.writing_grid for w in words if w.writing_grid] == [
        w.writing_grid for w in page.paragraphs[1].words if w.writing_grid
    ]
    state["changes"]["1"]["1"] = "La ________ ou le sont là."
    with pytest.raises(InvalidDocument, match="grille"):
        review.read_page(state, 1)


def test_vision_cannot_attach_a_grid_to_the_wrong_block():
    page, _ = sentence()
    raw = BytesIO()
    Image.new("RGB", (800, 450), "white").save(raw, "PNG")

    def generate(payload):
        assert '"grilles": [1, 2]' in payload["prompt"]
        return json.dumps(
            {
                "cases": 0,
                "blancs": 0,
                "dessins": 0,
                "coupe": False,
                "action": "support",
                "bloc": 2,
                "grilles": [2, 1],
            }
        )

    checked = check_exercises(raw.getvalue(), page, "local", generate)
    assert checked.paragraphs == page.paragraphs
    assert any("grille" in msg for msg in checked.alerts)


@pytest.mark.skipif(not shutil.which("libreoffice"), reason="Rendu Word nécessaire")
def test_grids_of_different_heights_share_a_row_without_false_alerts(tmp_path):
    raster = Image.new("RGB", (800, 450), "white")
    draw = ImageDraw.Draw(raster)
    grid(draw, 100, 120)
    grid(draw, 460, 120)
    title = word("Complète les mots.", 10, 10, 320, 40)
    blocks = [OcrParagraph((title,))]
    for box in (SourceBox(50, 80, 320, 205), SourceBox(400, 108, 670, 177)):
        data = BytesIO()
        raster.crop((box.left, box.top, box.right, box.bottom)).save(data, "PNG")
        blocks.append(SourceFigure(box, data.getvalue(), 145))
    _, doc = build(raster, blocks, [title])
    path = tmp_path / "ligne.docx"
    doc.save(path)
    alerts = {}
    pages, _ = render_document(path, "DejaVu Sans", exercise_alerts=alerts)
    assert pages
    assert not alerts.get(1)


@pytest.mark.skipif(not shutil.which("libreoffice"), reason="Rendu Word nécessaire")
def test_render_detects_a_missing_or_duplicate_grid(tmp_path):
    _, doc = sentence()
    path = tmp_path / "grilles.docx"
    doc.save(path)
    pages, _ = render_document(path, "DejaVu Sans", exercise_alerts={})
    assert pages
    pdf = path.with_suffix(".pdf")
    assert not check_workspaces(pdf, doc, double_a5=False)
    assert (
        len(doc.element.body.xpath('.//w:bookmarkStart[contains(@w:name,"PepWork")]'))
        == 2
    )
    original = path.read_bytes()
    for duplicate in (False, True):
        modified = Document(BytesIO(original))
        paragraph = modified.paragraphs[1]
        if duplicate:
            run = paragraph._p.xpath("./w:r[w:drawing]")[-1]
            run.addnext(deepcopy(run))
        else:
            drawing = paragraph._p.xpath(".//w:drawing")[0]
            drawing.getparent().remove(drawing)
        modified.save(path)
        pages, _ = render_document(path, "DejaVu Sans", exercise_alerts={})
        assert pages
        assert any(
            "grille" in issue.message
            for issue in check_workspaces(pdf, modified, double_a5=False)
        )


def test_each_syllable_table_keeps_its_own_grid_without_a_duplicate():
    raster = Image.new("RGB", (800, 450), "white")
    draw = ImageDraw.Draw(raster)
    title = word("Mets les syllabes dans l’ordre puis écris.", 10, 10, 600, 40)
    blocks = [OcrParagraph((title,))]
    words = [title]
    for x in (100, 330, 560):
        grid(draw, x, 170)
        syllable = word("sa", x + 20, 82, x + 65, 103)
        words.append(syllable)
        blocks.append(
            OcrTable((((syllable,), ()),), (1, 1), SourceBox(x - 10, 70, x + 150, 232))
        )
    page, doc = build(raster, blocks, words)
    assert len(doc.tables) == len(doc.inline_shapes) == 3
    assert all(p.paragraph_format.space_before.pt >= 4 for p in doc.paragraphs[1:])
    raw = BytesIO()
    raster.save(raw, "PNG")
    checked = check_exercises(
        raw.getvalue(),
        page,
        "local",
        lambda payload: json.dumps(
            {
                "cases": 0,
                "blancs": 0,
                "dessins": 0,
                "coupe": False,
                "action": "support",
                "bloc": 2,
                "grilles": [3, 5, 7],
            }
        ),
    )
    assert not any("grille" in msg for msg in checked.alerts)
    assert [
        b.kind if isinstance(b, SourceFigure) else "table" for b in page.paragraphs[1:]
    ] == ["table", "answer"] * 3


def test_an_existing_picture_with_a_grid_is_not_duplicated():
    raster = Image.new("RGB", (800, 450), "white")
    grid(ImageDraw.Draw(raster), 130, 120)
    data = BytesIO()
    raster.crop((70, 80, 300, 225)).save(data, "PNG")
    title = word("Écris la lettre.", 10, 10, 210, 40)
    picture = SourceFigure(SourceBox(70, 80, 300, 225), data.getvalue(), 140)
    page, doc = build(raster, [OcrParagraph((title,)), picture], [title])
    assert len(doc.inline_shapes) == 1
    assert len(page.paragraphs[1].writing_grids) == 1


def test_a_table_of_values_is_not_an_empty_writing_area():
    raster = Image.new("RGB", (800, 450), "white")
    grid(ImageDraw.Draw(raster), 130, 120)
    title = word("Observe les valeurs.", 10, 10, 310, 40)
    value = word("12", 160, 122, 180, 138)
    table = OcrTable((((value,), ()),), (1, 1), SourceBox(90, 90, 300, 230))
    page, doc = build(raster, [OcrParagraph((title,)), table], [title, value])
    assert len(doc.tables) == 1
    assert not doc.inline_shapes


def test_a_grid_seen_as_a_table_inside_an_illustration_appears_only_once():
    raster = Image.new("RGB", (800, 450), "white")
    grid(ImageDraw.Draw(raster), 430, 120)
    title = word("Complète les mots.", 10, 10, 260, 40)
    images = []
    for box, kind in [
        (SourceBox(50, 80, 650, 200), "figure"),
        (SourceBox(420, 110, 585, 180), "table"),
    ]:
        data = BytesIO()
        raster.crop((box.left, box.top, box.right, box.bottom)).save(data, "PNG")
        images.append(SourceFigure(box, data.getvalue(), box.right - box.left, kind))
    page, doc = build(raster, [OcrParagraph((title,)), *images], [title])
    assert len(doc.inline_shapes) == 1
    assert page.paragraphs[1].kind == "figure"
    assert len(page.paragraphs[1].writing_grids) == 1


def test_only_the_grid_picture_is_marked_in_a_mixed_row():
    raster = Image.new("RGB", (800, 450), "white")
    grid(ImageDraw.Draw(raster), 430, 120)
    title = word("Complète les mots.", 10, 10, 260, 40)
    images = []
    for box in (SourceBox(50, 80, 400, 200), SourceBox(420, 110, 585, 180)):
        data = BytesIO()
        raster.crop((box.left, box.top, box.right, box.bottom)).save(data, "PNG")
        images.append(SourceFigure(box, data.getvalue(), 145))
    page, doc = build(raster, [OcrParagraph((title,)), *images], [title])
    assert len(doc.inline_shapes) == 2
    assert (
        len(doc.element.body.xpath('.//w:bookmarkStart[contains(@w:name,"PepWork")]'))
        == 1
    )


def test_a_framed_task_with_separate_pictures_and_a_grid_keeps_the_whole_frame():
    raster = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(raster)
    frame = SourceBox(60, 85, 610, 190)
    draw.rectangle((60, 85, 609, 189), outline="blue")
    draw.ellipse((100, 110, 150, 165), fill="red")
    grid(draw, 430, 120)
    title = word("Complète les mots.", 10, 10, 260, 40)
    blocks = [OcrParagraph((title,))]
    for box, kind in [
        (SourceBox(90, 100, 160, 170), "figure"),
        (SourceBox(420, 110, 585, 180), "table"),
    ]:
        data = BytesIO()
        raster.crop((box.left, box.top, box.right, box.bottom)).save(data, "PNG")
        blocks.append(SourceFigure(box, data.getvalue(), 145, kind))
    page, doc = build(raster, blocks, [title], (frame,))
    assert len(doc.inline_shapes) == 1
    assert page.paragraphs[1].box == frame
    assert len(page.paragraphs[1].writing_grids) == 1


def test_two_questions_keep_a_grid_each_when_one_is_already_recognized():
    raster = Image.new("RGB", (800, 450), "white")
    draw = ImageDraw.Draw(raster)
    grid(draw, 180, 130, 420)
    grid(draw, 35, 285, 560)
    title = word("7. Réponds aux questions.", 10, 10, 525, 40)
    first = word("Quel animal ?", 25, 70, 255, 104)
    prefix = word("C’est", 25, 140, 108, 167)
    second = word("Quelle plante ?", 25, 237, 300, 260)
    data = BytesIO()
    raster.crop((30, 280, 600, 342)).save(data, "PNG")
    answer = SourceFigure(SourceBox(30, 280, 600, 342), data.getvalue(), 350, "answer")
    blocks = [OcrParagraph((x,)) for x in (title, first, prefix, second)]
    page, doc = build(raster, [*blocks, answer], [title, first, prefix, second])
    assert len(doc.inline_shapes) == 2
    assert len(page.exercises) == 1
    assert page.exercises[0].number == 7
    assert doc.paragraphs[2]._p.xpath(".//w:drawing")
    assert doc.paragraphs[2].text.strip() == "C’est"
    assert doc.paragraphs[-1]._p.xpath(".//w:drawing")
    assert page.paragraphs[-1].box == page.paragraphs[-1].writing_grids[0]
