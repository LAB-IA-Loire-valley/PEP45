from io import BytesIO

from docx import Document
from pdf_samples import build_pdf
from PIL import Image, ImageDraw

from src.adapters.ai.surya_reader import parse_surya_page
from src.adapters.pdf.ocr import open_pdf_ocr
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import OcrParagraph
from src.domain.profiles import ProfileSettings


def complex_page():
    pdf = build_pdf(b"""
    BT /F1 11 Tf 20 360 Td (PROBLEME 1) Tj ET
    BT /F1 11 Tf 220 360 Td (PROBLEME 2) Tj ET
    BT /F1 11 Tf 20 335 Td (Lina a 45 cartes.) Tj ET
    BT /F1 11 Tf 220 335 Td (Paul a 9 cubes.) Tj ET
    BT /F1 11 Tf 20 312 Td (Combien en reste-t-il ?) Tj ET
    BT /F1 11 Tf 220 312 Td (Combien en a-t-il ?) Tj ET
    20 280 130 15 re S
    """)

    def reader(image, number, width):
        blocks = [
            ("SectionHeader", [210, 25, 390, 50], "PROBLEME 2"),
            ("Text", [210, 52, 390, 99], "Paul a 9 cubes. Combien en a-t-il ?"),
            ("SectionHeader", [10, 25, 190, 50], "PROBLEME 1"),
            ("Text", [10, 52, 190, 99], "Lina a 48 cartes. Combien en reste-t-il ?"),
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

    with open_pdf_ocr(pdf, read_surya=reader) as recognize:
        return recognize(1)


def test_native_columns_keep_each_problem_and_its_original_numbers():
    page = complex_page()
    text = [
        " ".join(w.text for w in p.words)
        for p in page.paragraphs
        if isinstance(p, OcrParagraph)
    ]
    assert text[:2] == ["PROBLEME 1", "Lina a 45 cartes. Combien en reste-t-il ?"]
    assert text.index("PROBLEME 2") < text.index("Paul a 9 cubes. Combien en a-t-il ?")
    assert page.needs_layout_review
    assert len(page.exercises) == 2


def test_reconstructed_problem_keeps_its_question_in_word(profile_settings):
    page = complex_page()
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [page], ProfileSettings(**profile_settings)
            )
        )
    )
    assert doc.paragraphs[0].paragraph_format.keep_with_next
    assert doc.paragraphs[1].paragraph_format.keep_together
    assert "PAGE" in doc.sections[0].footer._element.xml


def test_checkbox_items_are_distinct_and_not_lost():
    data = BytesIO()
    Image.new("RGB", (200, 300), "white").save(data, "PNG")
    page = parse_surya_page(
        data.getvalue(),
        {
            "image_bbox": [0, 0, 200, 300],
            "blocks": [
                dict(
                    label="ListGroup",
                    bbox=[12, 15, 170, 120],
                    html='<ul><li><input type="checkbox"/> Choix A</li><li><input type="checkbox"/> Choix B</li></ul>',
                )
            ],
        },
        page_number=1,
        width_points=300,
    )
    assert [p.words[0].text for p in page.paragraphs] == ["☐ Choix A", "☐ Choix B"]


def test_native_blank_is_recovered_before_unit():
    pdf = build_pdf(b"""
    BT /F1 12 Tf 25 350 Td (1 Complete.) Tj ET
    BT /F1 12 Tf 25 290 Td (La mesure est de) Tj ET
    125 290 m 160 290 l S
    BT /F1 12 Tf 165 290 Td (cm.) Tj ET
    BT /F1 12 Tf 25 210 Td (2 Calcule.) Tj ET
    BT /F1 12 Tf 25 180 Td (3 + 2 = ___) Tj ET
    """)

    def reader(image, number, width):
        blocks = [
            ("SectionHeader", [10, 25, 190, 60], "1 Complete."),
            ("Text", [10, 90, 200, 125], "La mesure est de ..... cm."),
            ("SectionHeader", [10, 165, 190, 200], "2 Calcule."),
            ("Text", [10, 200, 200, 230], "3 + 2 = ___"),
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

    with open_pdf_ocr(pdf, read_surya=reader) as recognize:
        page = recognize(1)
    assert "La mesure est de ________ cm." in [
        w.text for p in page.paragraphs for w in p.words
    ]


def test_visual_review_checks_exercises_independently(monkeypatch):
    from src.adapters.ai import ollama_vision

    calls = []

    def answer(payload):
        calls.append(payload["prompt"])
        return '{"cases":3,"blancs":0,"dessins":0,"coupe":false}'

    monkeypatch.setattr(ollama_vision, "_generate", answer)
    data = BytesIO()
    Image.new("RGB", (1667, 1667), "white").save(data, "PNG")
    result = ollama_vision.OllamaPageReviewer("local").classify_layout(
        data.getvalue(), complex_page()
    )
    assert len(calls) == 2
    assert any("cases" in reason for reason in result.alerts)


def test_response_lines_are_kept_in_horizontal_order_even_with_descenders():
    from src.adapters.exercises import structure as exercises
    from src.domain.ocr import OcrWord, SourceBox

    words = [
        OcrWord("une p", False, SourceBox(10, 2, 48, 38)),
        OcrWord("un tr", False, SourceBox(110, 4, 150, 20)),
    ]
    rules = [SourceBox(50, 20, 90, 21), SourceBox(151, 20, 194, 21)]
    assert (
        exercises.fill_line(words, rules, "une p un tr")
        == "une p ________ un tr ________"
    )


def test_numbered_problems_sort_three_units_and_keep_their_own_question():
    from src.adapters.exercises.structure import group_exercises
    from src.domain.ocr import OcrPage, OcrWord, SourceBox

    blocks = tuple(
        OcrParagraph((OcrWord(t, False, SourceBox(0, 0, 10, 10)),))
        for t in ("Problème 3", "C ?", "Problème 2", "B ?", "Problème 1", "A ?")
    )
    result = group_exercises(OcrPage(1, (), paragraphs=blocks))
    assert [b.words[0].text for b in result.paragraphs if b.role != "answer"] == [
        "Problème 1",
        "A ?",
        "Problème 2",
        "B ?",
        "Problème 3",
        "C ?",
    ]


def test_separate_number_keeps_the_instruction_and_picture_together():
    from src.adapters.exercises.structure import group_exercises
    from src.domain.ocr import OcrPage, OcrWord, SourceBox

    blocks = tuple(
        OcrParagraph((OcrWord(t, False, SourceBox(i * 15, 10, i * 15 + 10, 20)),))
        for i, t in enumerate(("7", "Trace un cercle."))
    )
    page = group_exercises(OcrPage(1, (), paragraphs=blocks))
    assert page.exercises[0].number == 7
    assert page.paragraphs[0].words[0].text == "7 Trace un cercle."


def test_fill_line_never_substitutes_a_guessed_digit():
    from src.adapters.exercises.structure import fill_line
    from src.domain.ocr import OcrWord, SourceBox

    words = [
        OcrWord("7", False, SourceBox(10, 2, 48, 38)),
        OcrWord("12", False, SourceBox(110, 4, 150, 20)),
    ]
    assert (
        fill_line(
            words, [SourceBox(50, 20, 90, 21), SourceBox(151, 20, 194, 21)], "8 12"
        )
        == "7 ________ 12 ________"
    )


def test_word_leaves_working_space_around_a_point_for_a_compass(profile_settings):
    from src.adapters.exercises.structure import group_exercises
    from src.domain.ocr import OcrPage, OcrWord, SourceBox, SourceFigure

    data = BytesIO()
    Image.new("RGB", (40, 40), "white").save(data, "PNG")
    prompt = OcrParagraph(
        (
            OcrWord(
                "7 Trace un cercle de centre A et de rayon 4 cm.",
                False,
                SourceBox(0, 0, 350, 25),
            ),
        )
    )
    marker = SourceFigure(SourceBox(100, 150, 140, 190), data.getvalue(), 24)
    page = group_exercises(OcrPage(1, (), paragraphs=(prompt, marker)))
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [page], ProfileSettings(**profile_settings)
            )
        )
    )
    assert doc.paragraphs[1].paragraph_format.space_before.mm >= 40
    assert doc.paragraphs[1].paragraph_format.space_after.mm >= 40


def test_answer_line_does_not_replace_a_native_unit():
    from src.adapters.exercises.structure import fill_line
    from src.domain.ocr import OcrWord, SourceBox

    items = [
        OcrWord(t, False, SourceBox(x, 2, x + 10, 20))
        for t, x in [("Il y a", 1), ("L", 55), ("cL.", 160)]
    ]
    assert (
        fill_line(
            items,
            [SourceBox(20, 20, 45, 21), SourceBox(90, 20, 140, 21)],
            "Il y a ... L ... cL.",
        )
        == "Il y a ________ L ________ cL."
    )


def test_matching_exercise_keeps_the_two_lists_and_dots_in_source_order():
    from src.adapters.exercises.structure import fuse_native
    from src.adapters.pdf.pdf_native import NativeLayer
    from src.domain.ocr import OcrPage, OcrWord, SourceBox, SourceFigure

    data = BytesIO()
    Image.new("RGB", (500, 500), "white").save(data, "PNG")
    lines = tuple(
        (OcrWord(t, False, SourceBox(x, y, x + 100, y + 22)),)
        for t, x, y in [
            ("1 Relie les mots.", 10, 10),
            ("A •", 10, 70),
            ("• B", 320, 70),
            ("C •", 10, 210),
            ("• D", 320, 210),
            ("2 Calcule.", 10, 300),
        ]
    )
    layout = OcrPage(1, lines, paragraphs=tuple(OcrParagraph(row) for row in lines))
    result = fuse_native(layout, layout, NativeLayer(lines, ()), data.getvalue(), 400)
    assert isinstance(result.paragraphs[1], SourceFigure)
    assert result.paragraphs[1].box.bottom < 300
    assert result.paragraphs[2].words[0].text == "2 Calcule."


def test_illustrated_surya_grid_replaces_duplicate_figures_and_table(profile_settings):
    from src.adapters.exercises.structure import fuse_native
    from src.adapters.pdf.pdf_native import NativeLayer
    from src.domain.ocr import OcrPage, OcrWord, SourceBox, SourceFigure

    data = BytesIO()
    with Image.new("RGB", (500, 500), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 95, 445, 178), fill="orange")
        draw.rectangle((50, 206, 445, 288), fill="blue")
        image.save(data, "PNG")
    raw = data.getvalue()
    instruction = "Entoure la bonne réponse."
    following = "2 Calcule la somme."
    layout = parse_surya_page(
        raw,
        {
            "image_bbox": [0, 0, 500, 500],
            "blocks": [
                {"label": "Text", "bbox": [45, 50, 340, 75], "html": instruction},
                {
                    "label": "Table",
                    "bbox": [45, 80, 455, 306],
                    "html": "<table><tr><td><img alt='A'>Verre A</td><td>12 cL</td></tr>"
                    "<tr><td><img alt='B'>Verre B</td><td>15 cL</td></tr></table>",
                },
                {"label": "Text", "bbox": [45, 350, 340, 375], "html": following},
            ],
        },
        page_number=1,
        width_points=400,
    )
    bands = (
        SourceFigure(SourceBox(50, 95, 445, 178), raw, 320),
        SourceFigure(SourceBox(50, 206, 445, 288), raw, 320),
    )
    lines = (
        (OcrWord(instruction, False, SourceBox(45, 50, 340, 75)),),
        (OcrWord(following, False, SourceBox(45, 350, 340, 375)),),
    )
    base = OcrPage(1, lines, bands, tuple(OcrParagraph(row) for row in lines))
    result = fuse_native(base, layout, NativeLayer(lines, ()), raw, 400)
    before, support, after = result.paragraphs
    assert before.words[0].text == instruction
    assert after.words[0].text == following
    assert isinstance(support, SourceFigure)
    assert all(support.box.contains(band.box) for band in bands)
    assert result.figures == (support,)
    assert any("grille illustrée" in alert.lower() for alert in result.alerts)

    profile = ProfileSettings(
        **profile_settings, page_layout="double_a5", fit_tables=True
    )
    output = Document(BytesIO(WordFormatter().format_text_pages([result], profile)))
    assert not output.tables
    assert len(output.inline_shapes) == 1


def test_spacing_in_partial_words_follows_only_matching_visual_characters():
    from src.adapters.exercises.structure import fill_line
    from src.domain.ocr import OcrWord, SourceBox

    fragments = [
        OcrWord("une cor b", False, SourceBox(10, 5, 65, 20)),
        OcrWord("un ab", False, SourceBox(125, 5, 170, 20)),
    ]
    rules = [SourceBox(68, 20, 98, 21), SourceBox(175, 20, 205, 21)]
    result = fill_line(fragments, rules, "une corb.... un ax....")
    assert result == "une corb ________ un ab ________"
