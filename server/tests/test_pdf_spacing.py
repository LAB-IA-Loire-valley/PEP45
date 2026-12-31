import json
from io import BytesIO

import pytest
from docx import Document
from pdf_samples import build_pdf
from PIL import Image
from pypdfium2 import PdfDocument

from src.adapters.ai.ollama_text import OllamaInstructionAdapter
from src.adapters.exercises.structure import _phrase, fuse_native
from src.adapters.pdf.ocr import _render_pdf_page
from src.adapters.pdf.pdf_native import NativeLayer
from src.adapters.reading.spacing import reconcile_spaces
from src.adapters.storage.job_files import JobFiles
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceBox, SourceSpan
from src.domain.profiles import ProfileSettings
from src.worker.main import process_next_job


def test_native_spaces_survive_a_visual_reading_with_joined_words():
    words = [OcrWord("Lina il pleut le thé", False, SourceBox(0, 0, 370, 30))]
    assert _phrase(words, "Linail pleutle thé") == "Lina il pleut le thé"


def test_two_source_lines_keep_their_boundary_without_calling_the_model():
    title = OcrWord("Lis les mots.", False, SourceBox(10, 10, 300, 40))
    line1 = OcrWord("Lina", False, SourceBox(10, 80, 110, 110))
    line2 = OcrWord("Yann", False, SourceBox(10, 140, 110, 170))
    hint = OcrWord("LinaYann", False, SourceBox(10, 80, 110, 170))
    layout = OcrPage(1, (), paragraphs=(OcrParagraph((title,)), OcrParagraph((hint,))))
    raster = BytesIO()
    Image.new("RGB", (800, 360), "white").save(raster, "PNG")
    page = fuse_native(
        layout,
        layout,
        NativeLayer(((title,), (line1,), (line2,)), ()),
        raster.getvalue(),
        500,
    )
    assert page.paragraphs[1].spacing_hint is None
    assert page.paragraphs[1].words[0].text == "Lina Yann"


def test_wide_gaps_in_one_pdf_text_object_separate_list_entries(profile_settings):
    source = build_pdf(
        b"BT /F1 14 Tf 30 310 Td [(Lina ) -2100 (il pleut ) -2100 (le chat)] TJ ET"
    )
    with PdfDocument(source) as pdf:
        rendered = _render_pdf_page(pdf, 1, positioned=True, detect_emphasis=True)
    box = SourceBox(0, 0, 1400, 550)
    layout = OcrPage(
        1, (), paragraphs=(OcrParagraph((OcrWord("Linail pleutle chat", False, box),)),)
    )
    page = fuse_native(
        layout, layout, rendered.native, rendered.image, rendered.width_points
    )
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [page], ProfileSettings(**profile_settings)
            )
        )
    )
    assert doc.paragraphs[0].text == "Lina\u2003il pleut\u2003le chat"


def ambiguous_page():
    raster = BytesIO()
    Image.new("RGB", (800, 360), "white").save(raster, "PNG")
    title = OcrWord("Lis les mots.", False, SourceBox(10, 10, 300, 40))
    body = OcrWord(
        "Lechat dort.",
        False,
        SourceBox(10, 80, 460, 110),
        source_spans=(SourceSpan(2, 6, color="FF0000"),),
    )
    hint = OcrWord("Le chat dort.", False, body.box)
    layout = OcrPage(1, (), paragraphs=(OcrParagraph((title,)), OcrParagraph((hint,))))
    return fuse_native(
        layout, layout, NativeLayer(((title,), (body,)), ()), raster.getvalue(), 500
    )


def test_qwen_only_selects_disputed_spaces_and_keeps_source_color():
    page = ambiguous_page()

    def generate(payload):
        assert "Lis les mots." in payload["prompt"]
        assert "Lechat dort." in payload["prompt"]
        assert "Le chat dort." in payload["prompt"]
        return json.dumps({"choix": [{"bloc": 2, "espaces": [2], "incertain": False}]})

    result = OllamaInstructionAdapter("local", generate).resolve_spacing(page)
    word = result.paragraphs[1].words[0]
    assert word.text == "Le chat dort."
    assert word.source_spans == (SourceSpan(3, 7, color="FF0000"),)
    assert not result.alerts


@pytest.mark.parametrize(
    "reply",
    [
        {"bloc": 2, "espaces": [1, 2], "incertain": False},
        {"bloc": 2, "espaces": [2], "incertain": True},
        {"bloc": 2, "espaces": [2], "incertain": False, "texte": "Le chien dort."},
        {"bloc": 2, "espaces": [True], "incertain": False},
        {"bloc": 1, "espaces": [2], "incertain": False},
    ],
)
def test_invalid_or_uncertain_spaces_keep_the_native_text_and_request_review(reply):
    page = ambiguous_page()
    result = OllamaInstructionAdapter(
        "local", lambda _: json.dumps({"choix": [reply]})
    ).resolve_spacing(page)
    assert result.paragraphs[1].words[0].text == "Lechat dort."
    assert any("espaces" in a for a in result.alerts)
    assert result.needs_layout_review


def test_numbers_units_and_the_blanks_are_unchanged():
    words = [OcrWord("12 mWh ________ 3,5 L", False, SourceBox(10, 10, 400, 40))]
    assert _phrase(words, "12mWh ____ ____ 3,5L") == words[0].text


def test_units_are_not_split_even_when_the_ocr_inserts_spaces():
    native = "12 mWh et 3,5 kWh"
    word = OcrWord(native, False, SourceBox(0, 0, 400, 40))
    assert reconcile_spaces(native, "12 m Wh et 3,5 k Wh", [[word]], {}) == (
        native,
        None,
    )


def test_an_isolated_wide_gap_does_not_turn_an_instruction_into_a_list():
    word = OcrWord("6. tu vois", False, SourceBox(0, 0, 160, 20))
    glyphs = {
        word: (
            (0, 9),
            (10, 14),
            (55, 64),
            (65, 74),
            (116, 125),
            (126, 134),
            (135, 140),
            (141, 150),
        )
    }
    assert reconcile_spaces(word.text, word.text, [[word]], glyphs) == (
        "6. tu vois",
        None,
    )


def test_a_list_boundary_survives_the_transition_between_rows():
    first = OcrWord("Ab Cd Ef", False, SourceBox(0, 0, 155, 20))
    second = OcrWord("Gh Ij Kl", False, SourceBox(0, 32, 155, 52))
    glyphs = ((0, 8), (9, 17), (56, 64), (65, 73), (110, 118), (119, 127))
    text = first.text + " " + second.text
    result, alt = reconcile_spaces(
        text, "AbCdEfGhIjKl", [[first], [second]], {first: glyphs, second: glyphs}
    )
    assert result == "Ab\u2003Cd\u2003Ef\u2003Gh\u2003Ij\u2003Kl"
    assert alt is None


def test_spaced_capitals_in_a_heading_form_one_word_when_the_visual_reading_agrees():
    words = [
        OcrWord(letter, False, SourceBox(i * 14, 0, i * 14 + 10, 20))
        for i, letter in enumerate("CHRONO")
    ]
    glyphs = {word: ((word.box.left, word.box.right),) for word in words}
    native = "C H R O N O"
    assert reconcile_spaces(native, "CHRONO", [words], glyphs) == ("CHRONO", None)
    assert reconcile_spaces(native, native, [words], glyphs) == (native, None)
    assert reconcile_spaces(native, "CHRONO", [words], {}) == (native, "CHRONO")


def test_distinct_capital_words_in_a_display_heading():
    letters = "ENLIGNE"
    words = [
        OcrWord(letter, False, SourceBox(i * 14, 0, i * 14 + 10, 20))
        for i, letter in enumerate(letters)
    ]
    glyphs = {word: ((word.box.left, word.box.right),) for word in words}
    assert reconcile_spaces("E N L I G N E", "EN LIGNE", [words], glyphs) == (
        "EN LIGNE",
        None,
    )


@pytest.mark.parametrize(
    "native,visual", [("25cL", "25 cL"), ("20€", "20 €"), ("14x5", "14 x 5")]
)
def test_keep_the_space_when_only_the_visual_reading_separates_a_unit_or_operator(
    native, visual
):
    word = OcrWord(native, False, SourceBox(0, 0, 100, 20))
    assert reconcile_spaces(native, visual, [[word]], {}) == (visual, None)
    assert reconcile_spaces(visual, native, [[word]], {}) == (visual, None)


def test_short_fragments_of_a_coloured_word_stay_together():
    parts = [
        OcrWord("bou", False, SourceBox(0, 0, 30, 40)),
        OcrWord("ge", False, SourceBox(37, 0, 57, 40)),
        OcrWord(
            "s",
            False,
            SourceBox(63, 0, 72, 40),
            source_spans=(SourceSpan(0, 1, color="999999"),),
        ),
        OcrWord("pas", False, SourceBox(88, 0, 118, 40)),
    ]
    glyphs = {
        word: tuple(
            (word.box.left + 10 * i, word.box.left + 10 * i + 9)
            for i in range(len(word.text))
        )
        for word in parts
    }
    assert reconcile_spaces("bou ge s pas", "bouges pas", [parts], glyphs) == (
        "bouges pas",
        None,
    )


def test_a_word_after_an_answer_blank_keeps_its_final_letter():
    from src.adapters.exercises.structure import fill_line

    words = [
        OcrWord("Elle", False, SourceBox(0, 0, 50, 20)),
        OcrWord("va", False, SourceBox(150, 0, 170, 20)),
        OcrWord("à l’écol e.", False, SourceBox(300, 0, 420, 20)),
    ]
    rules = [SourceBox(55, 20, 145, 21), SourceBox(180, 20, 280, 21)]
    assert (
        fill_line(words, rules, "Elle .... va .... à l’école.")
        == "Elle ________ va ________ à l’école."
    )


def test_a_single_line_is_preserved_when_the_ocr_describes_it_with_dots():
    raster = BytesIO()
    Image.new("RGB", (800, 360), "white").save(raster, "PNG")
    prefix = OcrWord("Luc va", False, SourceBox(10, 80, 100, 110))
    tail = OcrWord("l’écol e.", False, SourceBox(240, 80, 390, 110))
    positions = tuple((240 + 12 * i, 250 + 12 * i) for i in range(len("l’école.")))
    native = NativeLayer(
        ((prefix, tail),),
        (),
        (SourceBox(110, 110, 230, 112),),
        glyph_bounds={tail: positions},
    )
    layout = OcrPage(
        1,
        (),
        paragraphs=(
            OcrParagraph(
                (OcrWord("Luc va .... l’école.", False, SourceBox(5, 70, 410, 120)),),
                label="Text",
            ),
        ),
    )
    page = fuse_native(layout, layout, native, raster.getvalue(), 500)
    assert page.paragraphs[0].words[0].text == "Luc va ________ l’école."


def test_overlapping_ink_inside_the_same_pdf_object_overrides_an_artificial_space():
    from src.adapters.reading.spacing import close_overlapping_letters

    word = OcrWord(
        "le pomm e",
        False,
        SourceBox(0, 0, 120, 40),
        source_spans=(SourceSpan(8, 9, color="999999"),),
    )
    glyphs = ((0, 10), (10, 20), (29, 40), (41, 52), (52, 65), (66, 82), (76, 87))
    corrected = close_overlapping_letters(word, glyphs)
    assert corrected.text == "le pomme"
    assert corrected.source_spans == (SourceSpan(7, 8, color="999999"),)


def test_spacing_review_works_without_the_instruction_option(
    client, profile_settings, tmp_path
):
    source = build_pdf(b"BT /F1 14 Tf 30 310 Td (Lis les mots.) Tj ET")
    calls = []

    def review_layout(_, page):
        return ambiguous_page()

    def generate(payload):
        calls.append(payload["model"])
        return json.dumps({"choix": [{"bloc": 2, "espaces": [2], "incertain": False}]})

    client.app.state.job_files = JobFiles(tmp_path)
    profile = client.post(
        "/profiles",
        json={
            **profile_settings,
            "simplify_instructions": False,
            "preserve_script": True,
        },
    ).json()
    response = client.post(
        "/adaptations/jobs",
        data={"profile_id": profile["id"]},
        files={"document": ("natif.pdf", source)},
    )
    adapter = OllamaInstructionAdapter("local", generate)
    assert process_next_job(
        client.app.state.jobs,
        client.app.state.job_files,
        review_pdf_layout=review_layout,
        review_pdf_spacing=adapter.resolve_spacing,
        adapt_pdf_text=adapter,
    )
    state = client.get(response.headers["Location"]).json()
    assert state["status"] == "succeeded"
    doc = Document(BytesIO(client.get(state["result_url"]).content))
    assert doc.paragraphs[1].text == "Le chat dort."
    assert calls == ["local"]
