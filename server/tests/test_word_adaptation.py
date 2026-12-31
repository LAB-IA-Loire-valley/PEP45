from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor

from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import Exercise, OcrPage, OcrParagraph, OcrWord, SourceBox
from src.domain.profiles import ProfileSettings

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def source_docx():
    document = Document()
    instruction = document.add_paragraph("Complète : ")
    instruction.add_run("______").underline = True
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Une donnée"
    document.sections[0].header.paragraphs[0].text = "Page 12"
    data = BytesIO()
    document.save(data)
    return data.getvalue()


@pytest.fixture
def profile_id(client, profile_settings):
    profile = client.post("/profiles", json=profile_settings)
    identifier = profile.json()["id"]
    yield identifier
    client.delete(f"/profiles/{identifier}")


def test_reconstructed_text_uses_word_capitals_and_letter_spacing(profile_settings):
    settings = ProfileSettings(**profile_settings, uppercase=True, letter_spacing=2)
    result = WordFormatter().format_text_pages([("Écris le prénom d’Ève.",)], settings)
    run = Document(BytesIO(result)).paragraphs[0].runs[0]
    assert run.text == "Écris le prénom d’Ève."
    assert run.font.all_caps is True
    assert run._element.rPr.find(qn("w:spacing")).get(qn("w:val")) == "40"


def test_profile_can_choose_an_editable_black_title_banner(profile_settings):
    title = OcrParagraph((OcrWord("Mesures", False),), "title")
    page = OcrPage(1, (), paragraphs=(title,), printed_number="12")
    settings = ProfileSettings(**profile_settings, black_title_banner=True)
    result = WordFormatter().format_text_pages([page], settings)
    paragraph = Document(BytesIO(result)).paragraphs[0]
    assert paragraph.text == "12. Mesures"
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert paragraph._element.pPr.find(qn("w:shd")).get(qn("w:fill")) == "000000"
    assert all(run.font.all_caps for run in paragraph.runs)
    assert str(paragraph.style.font.color.rgb) == "FFFFFF"


def test_pedagogical_paragraphs_inherit_editable_word_styles(profile_settings):
    blocks = (
        OcrParagraph((OcrWord("Les mesures", False),), "title"),
        OcrParagraph((OcrWord("Je m’entraîne", False),), "section"),
        OcrParagraph((OcrWord("Exercice 1", False),), "section"),
        OcrParagraph((OcrWord("Observe les graduations.", False),), "instruction"),
        OcrParagraph(
            (OcrWord("Quelle quantité lis-tu ?", False, source_underline=True),)
        ),
        OcrParagraph((OcrWord("________ cL", False),), "answer"),
    )
    page = OcrPage(
        1, (), paragraphs=blocks, exercises=(Exercise(2, 6, SourceBox(0, 0, 5, 5), 1),)
    )
    profile = ProfileSettings(
        **profile_settings, heading_font_size=26, letter_spacing=1
    )
    result = Document(BytesIO(WordFormatter().format_text_pages([page], profile)))
    assert [paragraph.style.name for paragraph in result.paragraphs] == [
        "Titre de leçon",
        "Rubrique d’adaptation",
        "Exercice",
        "Énoncé",
        "Question",
        "Réponse",
    ]
    for paragraph in result.paragraphs:
        assert paragraph.style.font.name == "Luciole"
        assert paragraph.style.paragraph_format.line_spacing == 1.5
        assert paragraph.paragraph_format.line_spacing is None
        assert all(
            run.font.name is None and run.font.size is None for run in paragraph.runs
        )
    assert result.paragraphs[0].style.font.size.pt == 26
    assert result.paragraphs[3].style.font.size.pt == 22
    assert result.paragraphs[4].runs[0].underline is True


@pytest.mark.parametrize("enabled", [True, False])
def test_preserves_script_font_and_letter_shapes_when_requested(
    profile_settings, enabled
):
    source = Document()
    script = source.styles.add_style("Modèle d’écriture", WD_STYLE_TYPE.CHARACTER)
    script.font.name = "Cursive standard"
    model = source.add_paragraph()
    model.add_run("lettre en script").font.name = "Cursive standard"
    model.add_run(" mot en script", style=script)
    model.add_run(" consigne ordinaire", style=script).font.name = "Arial"
    data = BytesIO()
    source.save(data)

    settings = ProfileSettings(
        **profile_settings, preserve_script=enabled, uppercase=True, letter_spacing=3
    )
    output = Document(BytesIO(WordFormatter().format(data.getvalue(), settings)))
    direct, inherited, ordinary = output.paragraphs[0].runs
    assert direct.font.name == ("Cursive standard" if enabled else "Luciole")
    assert inherited.font.name == (None if enabled else "Luciole")
    assert inherited.style.font.name == "Cursive standard"
    assert ordinary.font.name == "Luciole"
    for run in (direct, inherited, ordinary):
        assert run.font.size.pt == 22
        should_adjust_letters = not enabled or run is ordinary
        spacing = run._element.rPr.find(qn("w:spacing"))
        if should_adjust_letters:
            assert run.font.all_caps is True
            assert spacing.get(qn("w:val")) == "60"
        else:
            assert run.font.all_caps is None
            assert spacing is None


@pytest.mark.parametrize("enabled", [True, False])
def test_grayscale_converts_text_colors_without_removing_highlights(
    profile_settings, enabled
):
    source = Document()
    style = source.styles.add_style("Indice", WD_STYLE_TYPE.CHARACTER)
    style.font.color.rgb = RGBColor.from_string("FF0000")
    paragraph = source.add_paragraph()
    paragraph.add_run("Indice", style=style)
    direct = paragraph.add_run(" en bleu")
    direct.font.color.rgb = RGBColor.from_string("0000FF")
    direct.font.highlight_color = WD_COLOR_INDEX.YELLOW
    header = source.sections[0].header.paragraphs[0].add_run("Titre")
    themed = OxmlElement("w:color")
    themed.set(qn("w:val"), "FF0000")
    themed.set(qn("w:themeColor"), "accent1")
    header._element.get_or_add_rPr().append(themed)
    shaded = OxmlElement("w:color")
    shaded.set(qn("w:val"), "FFFFFF")
    shaded.set(qn("w:themeColor"), "background1")
    shaded.set(qn("w:themeShade"), "80")
    paragraph.add_run(" en gris")._element.get_or_add_rPr().append(shaded)
    data = BytesIO()
    source.save(data)

    settings = ProfileSettings(**profile_settings, grayscale=enabled)
    output = Document(BytesIO(WordFormatter().format(data.getvalue(), settings)))
    assert str(output.styles["Indice"].font.color.rgb) == (
        "4C4C4C" if enabled else "FF0000"
    )
    run = output.paragraphs[0].runs[1]
    assert str(run.font.color.rgb) == ("1D1D1D" if enabled else "0000FF")
    assert run.font.highlight_color is WD_COLOR_INDEX.YELLOW
    assert str(output.paragraphs[0].runs[2].font.color.rgb) == (
        "808080" if enabled else "FFFFFF"
    )
    header_color = output.sections[0].header.paragraphs[0].runs[0].font.color
    assert str(header_color.rgb) == ("797979" if enabled else "FF0000")
    assert (header_color.theme_color is None) is enabled


def adapt(client, profile_id, name, content):
    return client.post(
        "/adaptations/docx",
        data={"profile_id": str(profile_id)},
        files={"document": (name, content, DOCX_TYPE)},
    )


def test_adaptation_applies_profile_without_removing_document_content(
    client, profile_id, source_docx
):
    response = adapt(client, profile_id, "exemple.docx", source_docx)
    assert response.status_code == 200
    assert response.headers["content-type"] == DOCX_TYPE
    assert "attachment" in response.headers["content-disposition"]
    output = Document(BytesIO(response.content))
    instruction = output.paragraphs[0]
    cell = output.tables[0].cell(0, 0).paragraphs[0]
    header = output.sections[0].header.paragraphs[0]
    assert [instruction.text, cell.text, header.text] == [
        "Complète : ______",
        "Une donnée",
        "Page 12",
    ]
    assert instruction.runs[1].underline is True
    for paragraph in [instruction, cell, header]:
        assert paragraph.paragraph_format.line_spacing == 1.5
        for run in paragraph.runs:
            assert run.font.name == "Luciole"
            assert run.font.size.pt == 22
            assert run.bold is True


def test_adaptation_returns_404_for_unknown_profile(client, source_docx):
    assert adapt(client, uuid4(), "exemple.docx", source_docx).status_code == 404


@pytest.mark.parametrize(
    "filename,status", [("exemple.pdf", 415), ("exemple.docx", 422)]
)
def test_adaptation_rejects_unsupported_or_corrupt_input(
    client, profile_id, filename, status
):
    assert adapt(client, profile_id, filename, b"invalid").status_code == status


def test_adaptation_rejects_oversized_input(
    client, profile_id, source_docx, monkeypatch
):
    monkeypatch.setattr("src.api.adaptations.MAX_SOURCE_BYTES", 100)
    assert adapt(client, profile_id, "exemple.docx", source_docx).status_code == 413


def test_adaptation_rejects_oversized_expanded_docx(
    client, profile_id, source_docx, monkeypatch
):
    monkeypatch.setattr("src.adapters.word.formatter.MAX_EXPANDED_BYTES", 100)
    assert adapt(client, profile_id, "exemple.docx", source_docx).status_code == 413


def test_disabled_global_bold_preserves_existing_emphasis(
    client, profile_settings, source_docx
):
    source = Document(BytesIO(source_docx))
    source.paragraphs[0].runs[1].bold = True
    data = BytesIO()
    source.save(data)

    profile = client.post("/profiles", json={**profile_settings, "bold": False})
    identifier = profile.json()["id"]
    response = adapt(client, identifier, "exemple.docx", data.getvalue())

    assert response.status_code == 200
    paragraph = Document(BytesIO(response.content)).paragraphs[0]
    assert paragraph.runs[0].bold is None
    assert paragraph.runs[1].bold is True
    client.delete(f"/profiles/{identifier}")


@pytest.mark.parametrize("global_bold", [False, True])
def test_boxes_source_bold_and_updates_only_the_linked_instruction(
    client, profile_settings, global_bold
):
    source = Document()
    source.add_heading("Fiche de lecture", 1).runs[0].bold = True
    instruction = source.add_paragraph()
    instruction.add_run("Recopie ").italic = True
    instruction.add_run("les mots en ")
    instruction.add_run("gras.")
    support = source.add_paragraph("Le ")
    support.add_run("chat").bold = True
    support.add_run(" et le ")
    strong = source.styles.add_style("Indice en gras", WD_STYLE_TYPE.CHARACTER)
    strong.font.bold = True
    support.add_run("chien", style=strong)
    support.add_run(" dorment.")
    unrelated = source.add_paragraph("Relis la ")
    unrelated.add_run("page").bold = True
    data = BytesIO()
    source.save(data)

    profile = client.post(
        "/profiles",
        json={**profile_settings, "bold": global_bold, "box_source_bold": True},
    )
    assert profile.status_code == 201
    identifier = profile.json()["id"]
    response = adapt(client, identifier, "exemple.docx", data.getvalue())
    assert response.status_code == 200
    output = Document(BytesIO(response.content))
    heading, instruction, support, unrelated = output.paragraphs
    assert instruction.text == "Recopie les mots encadrés."
    assert instruction.runs[0].italic is True
    assert support.text == "Le chat et le chien dorment."
    assert not list(output.comments)
    framed = [
        run
        for paragraph in output.paragraphs
        for run in paragraph.runs
        if run._element.rPr.find(qn("w:bdr")) is not None
    ]
    assert [run.text for run in framed] == ["chat", "chien"]
    assert all(run.bold is global_bold for run in framed)
    assert bool(support.runs[0].bold) is global_bold
    assert heading.runs[0].bold is True
    assert unrelated.runs[-1].bold is True
    client.delete(f"/profiles/{identifier}")


@pytest.mark.parametrize("origin", ["docx", "pdf"])
def test_flags_an_instruction_when_the_source_bold_cannot_be_identified(
    profile_settings, origin
):
    settings = ProfileSettings(**profile_settings, box_source_bold=True)
    lines = ("Entoure les mots en gras.", "Cette phrase est entièrement en gras.")
    formatter = WordFormatter()
    if origin == "docx":
        source = Document()
        source.add_paragraph(lines[0])
        source.add_paragraph(lines[1]).runs[0].bold = True
        data = BytesIO()
        source.save(data)
        result = formatter.format(data.getvalue(), settings)
    else:
        result = formatter.format_text_pages([lines], settings)

    output = Document(BytesIO(result))
    assert tuple(p.text for p in output.paragraphs) == lines
    assert not output.element.xpath(".//w:bdr")
    (review,) = tuple(output.comments)
    assert "À relire" in review.text
    assert output.paragraphs[0]._element.xpath(".//w:commentRangeStart")


@pytest.mark.parametrize("source_mark", ["bold", "underline"])
@pytest.mark.parametrize(
    ("rendering", "reference", "property_name"),
    [
        ("box", "encadrés", "bdr"),
        ("underline", "soulignés", "u"),
        ("black_highlight", "surlignés en noir", "shd"),
    ],
)
def test_converts_only_the_source_words_referenced_by_the_instruction(
    profile_settings, source_mark, rendering, reference, property_name
):
    source = Document()
    original_reference = "en gras" if source_mark == "bold" else "soulignés"
    source.add_paragraph(f"Recopie les deux mots {original_reference} au singulier.")
    support = source.add_paragraph("Le ")
    setattr(support.add_run("chat"), source_mark, True)
    support.add_run(" et le ")
    style = source.styles.add_style("Repère source", WD_STYLE_TYPE.CHARACTER)
    setattr(style.font, source_mark, True)
    support.add_run("chien", style=style)
    support.add_run(" dorment.")
    data = BytesIO()
    source.save(data)

    settings = ProfileSettings.model_validate(
        {**profile_settings, "bold": True, f"source_{source_mark}_emphasis": rendering}
    )
    result = WordFormatter().format(data.getvalue(), settings)
    output = Document(BytesIO(result))

    instruction, support = output.paragraphs
    assert instruction.text == f"Recopie les deux mots {reference} au singulier."
    assert all(run.bold for run in support.runs)
    marks = [
        run
        for run in support.runs
        if run._element.xpath(f"./w:rPr/w:{property_name}[@w:val!='none']")
    ]
    assert [run.text for run in marks] == ["chat", "chien"]
    if rendering == "black_highlight":
        assert all(str(run.font.color.rgb) == "FFFFFF" for run in marks)
        assert all(
            run._element.xpath('./w:rPr/w:shd[@w:fill="000000"]') for run in marks
        )
    assert not list(output.comments)


def test_flags_a_replacement_that_would_make_two_source_groups_indistinguishable(
    profile_settings,
):
    source = Document()
    source.add_paragraph("Recopie les mots en gras et les mots soulignés.")
    paragraph = source.add_paragraph("Le ")
    paragraph.add_run("chat").bold = True
    paragraph.add_run(" et le ")
    paragraph.add_run("chien").underline = True
    paragraph.add_run(" dorment.")
    data = BytesIO()
    source.save(data)
    settings = ProfileSettings.model_validate(
        {
            **profile_settings,
            "source_bold_emphasis": "underline",
            "source_underline_emphasis": "preserve",
        }
    )
    output = Document(BytesIO(WordFormatter().format(data.getvalue(), settings)))
    assert output.paragraphs[0].text == source.paragraphs[0].text
    assert output.paragraphs[1].runs[1].bold
    assert output.paragraphs[1].runs[3].underline
    assert list(output.comments)
