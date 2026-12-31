from io import BytesIO

import pytest
from docx import Document
from docx.oxml.ns import qn
from docx.shared import RGBColor
from pydantic import ValidationError

from src.adapters.word.formatter import WordFormatter
from src.domain.profiles import ProfileSettings


def reformatted(text, profile_settings, aids, *, existing=False):
    doc = Document()
    p = doc.add_paragraph()
    p.add_run(text[:2]).bold = True
    second = p.add_run(text[2:])
    if existing:
        second.font.color.rgb = RGBColor.from_string("00AA00")
    out = BytesIO()
    doc.save(out)
    settings = ProfileSettings(**profile_settings, reading_aids=aids)
    return Document(BytesIO(WordFormatter().format(out.getvalue(), settings)))


def test_word_palette_preserves_text_punctuation_spaces_and_runs(profile_settings):
    text = "Le chat,  puis 42 photos."
    doc = reformatted(
        text, profile_settings, {"color_mode": "words", "palette": ["AA0000", "000000"]}
    )
    paragraph = doc.paragraphs[0]
    assert paragraph.text == text
    assert [
        (r.text, str(r.font.color.rgb)) for r in paragraph.runs if r.font.color.rgb
    ] == [
        ("Le", "AA0000"),
        ("chat", "000000"),
        ("puis", "AA0000"),
        ("photos", "000000"),
    ]
    assert paragraph.runs[0].bold


def test_reimport_recalculates_generated_colors_even_with_preservation_enabled(
    profile_settings,
):
    source = Document()
    paragraph = source.add_paragraph()
    paragraph.add_run("Original").font.color.rgb = RGBColor.from_string("00AA00")
    paragraph.add_run(" lecture")
    raw = BytesIO()
    source.save(raw)
    formatter = WordFormatter()
    first = ProfileSettings(
        **profile_settings,
        reading_aids={
            "color_mode": "words",
            "preserve_source": True,
            "palette": ["AA0000"],
        },
    )
    second = first.model_copy(
        update={
            "reading_aids": first.reading_aids.model_copy(
                update={"palette": ["0000CC"]}
            )
        }
    )
    result = Document(
        BytesIO(formatter.format(formatter.format(raw.getvalue(), first), second))
    )
    assert result.paragraphs[0].text == "Original lecture"
    assert [
        (r.text, str(r.font.color.rgb))
        for r in result.paragraphs[0].runs
        if r.font.color.rgb
    ] == [
        ("Original", "00AA00"),
        ("lecture", "0000CC"),
    ]


def test_context_resolves_homographs_by_occurrence_without_guessing(monkeypatch):
    from src.adapters.reading import reading_aids
    from src.domain.reading import ReadingAids

    monkeypatch.setattr(reading_aids, "analyze_batch", lambda _: {})
    aids = ReadingAids(
        silent_color="777777",
        phonemes=[{"sound": "ɑ̃", "color": "EE0000"}, {"sound": "s", "color": "0000EE"}],
    )
    text = "Les poules du couvent couvent. Des fils à coudre. Ses fils aînés. Les fils sont là."
    result = reading_aids.preview_annotations(text, aids, False)
    assert result["unresolved"] == ["fils"]
    assert [
        (part["text"], part["color"])
        for group in result["words"]
        for part in group["parts"]
        if part["color"]
    ] == [
        ("en", "EE0000"),
        ("t", "777777"),
        ("ent", "777777"),
        ("s", "777777"),
        ("l", "777777"),
        ("s", "0000EE"),
    ]
    assert reading_aids.unresolved_words("Les fils et le mot violent.", aids) == [
        "fils",
        "violent",
    ]


def test_syllables_phonemes_silent_letters_and_arcs_share_offsets(
    profile_settings, monkeypatch
):
    from src.adapters.reading import reading_aids

    monkeypatch.setattr(
        reading_aids,
        "analyze_batch",
        lambda _: {
            "photo": {
                "syllables": ["pho", "to"],
                "phonemes": [["f_ph", "ph"], ["o", "o"], ["t", "t"], ["o", "o"]],
            },
            "chat": {
                "syllables": ["chat"],
                "phonemes": [["s^", "ch"], ["a", "a"], ["#", "t"]],
            },
        },
    )
    text = "photo chat."
    doc = reformatted(
        text,
        profile_settings,
        {
            "arcs": True,
            "silent_color": "777777",
            "color_mode": "syllables",
            "palette": ["000088", "880000"],
            "phonemes": [{"sound": "f", "color": "008800"}],
        },
    )
    assert doc.paragraphs[0].text == text
    first_text = next(run for run in doc.paragraphs[0].runs if run.text)
    assert first_text.text == "ph"
    assert str(first_text.font.color.rgb) == "008800"
    assert any(
        r.text == "t" and str(r.font.color.rgb) == "777777"
        for r in doc.paragraphs[0].runs
    )
    assert (
        len(
            doc.paragraphs[0]._p.xpath(
                './w:bookmarkStart[starts-with(@w:name,"PEPArc_")]'
            )
        )
        == 3
    )


def test_only_certain_non_protected_segments_are_annotated(
    profile_settings, monkeypatch
):
    from src.adapters.reading import reading_aids

    monkeypatch.setattr(
        reading_aids,
        "analyze_batch",
        lambda _: {
            "photo": {
                "syllables": ["photo"],
                "phonemes": [["f_ph", "pH"], ["o", "oto"]],
            },
        },
    )
    doc = reformatted(
        "photo ph___",
        profile_settings,
        {
            "phonemes": [{"sound": "f", "style": "bold"}],
        },
    )
    assert doc.paragraphs[0].text == "photo ph___"
    assert not any(
        (r.style.style_id or "").startswith("PEP45") for r in doc.paragraphs[0].runs
    )
    assert not doc.paragraphs[0]._p.findall(qn("w:drawing"))


def test_reading_options_require_a_palette_when_color_is_enabled(profile_settings):
    with pytest.raises(ValidationError):
        ProfileSettings(
            **profile_settings, reading_aids={"color_mode": "words", "palette": []}
        )


def test_preview_uses_word_annotations_and_reports_unresolved_words(monkeypatch):
    from src.adapters.reading import reading_aids
    from src.domain.reading import ReadingAids

    monkeypatch.setattr(
        reading_aids,
        "analyze_batch",
        lambda words: (
            {
                "Chat": {
                    "syllables": ["Chat"],
                    "phonemes": [["s^", "Ch"], ["a", "a"], ["#", "t"]],
                }
            }
            if words == ["Chat"]
            else {}
        ),
    )
    preview = reading_aids.preview_annotations(
        "Chat et-ils",
        ReadingAids(arcs=True, silent_color="777777"),
        False,
    )

    assert (
        "".join(part["text"] for word in preview["words"] for part in word["parts"])
        == "Chat et-ils"
    )
    assert preview["words"][0]["arc"] == "24558D"
    assert preview["words"][0]["parts"][-1] == {
        "text": "t",
        "color": "777777",
        "style": None,
    }
    assert preview["unresolved"] == ["et-ils"]


def test_reading_settings_round_trip_and_can_be_cleared(client, profile_settings):
    settings = {
        **profile_settings,
        "reading_aids": {
            "color_mode": "words",
            "palette": ["A02030", "222222"],
            "cadence": 2,
            "phonemes": [{"sound": "f", "style": "bold"}],
        },
    }
    created = client.post("/profiles", json=settings)
    assert created.status_code == 201
    profile = created.json()
    endpoint = "/profiles/" + profile["id"]
    assert client.get(endpoint).json()["reading_aids"] == profile["reading_aids"]
    assert profile["reading_aids"]["cadence"] == 2
    cleared = client.put(endpoint, json={**settings, "reading_aids": None})
    assert cleared.status_code == 200
    assert client.get(endpoint).json()["reading_aids"] is None


def test_preview_endpoint_bounds_input_and_marks_words_without_analyzer(client):
    request = {
        "text": "Un chat, 42 mots.",
        "aids": {"color_mode": "words", "palette": ["AA0000", "000000"]},
    }
    response = client.post("/profiles/reading-preview", json=request)
    assert response.status_code == 200
    parts = response.json()["words"][0]["parts"]
    assert [(part["text"], part["color"]) for part in parts if part["color"]] == [
        ("Un", "AA0000"),
        ("chat", "000000"),
        ("mots", "AA0000"),
    ]
    too_long = client.post(
        "/profiles/reading-preview", json={**request, "text": "a" * 181}
    )
    assert too_long.status_code == 422


def test_source_pedagogical_frame_survives_reading_palette(profile_settings):
    doc = Document()
    doc.add_paragraph("Recopie les mots en gras.")
    sentence = doc.add_paragraph()
    sentence.add_run("chat").bold = True
    sentence.add_run(" et chien")
    out = BytesIO()
    doc.save(out)
    settings = ProfileSettings(
        **profile_settings,
        box_source_bold=True,
        reading_aids={"color_mode": "words", "palette": ["AA0000", "000000"]},
    )
    result = Document(BytesIO(WordFormatter().format(out.getvalue(), settings)))
    assert result.paragraphs[0].text == "Recopie les mots encadrés."
    assert result.paragraphs[1].runs[0].text == "chat"
    assert len(result.paragraphs[1].runs[0]._r.xpath("./w:rPr/w:bdr")) == 1
    assert result.paragraphs[1].runs[0].font.color.rgb is None


def test_pinned_engine_supports_french_grapheme_alignment():
    import os

    from src.adapters.reading.reading_aids import (
        ReadingAnalysisUnavailable,
        analyze_batch,
    )

    try:
        analysis = analyze_batch(["école", "photo", "chat", "parlent", "prudent"])
    except ReadingAnalysisUnavailable:
        if os.environ.get("PEP45_REQUIRE_READING_ANALYZER") == "1":
            raise
        pytest.skip("Installer le moteur de lecture pour vérifier le paquet réel.")
    assert analysis["école"]["syllables"] == ["é", "co", "le"]
    assert ["f_ph", "ph"] in analysis["photo"]["phonemes"]
    assert ["#", "t"] in analysis["chat"]["phonemes"]
    assert ["verb_3p", "nt"] in analysis["parlent"]["phonemes"]
    assert ["a~", "en"] in analysis["prudent"]["phonemes"]


def test_arcs_mark_the_exact_editable_range_in_double_a5(profile_settings, monkeypatch):
    from src.adapters.reading import reading_aids

    monkeypatch.setattr(
        reading_aids,
        "analyze_batch",
        lambda words: {
            key: {"syllables": parts, "phonemes": sounds}
            for key, parts, sounds in (
                (
                    "photo",
                    ["pho", "to"],
                    [["f_ph", "ph"], ["o", "o"], ["t", "t"], ["o", "o"]],
                ),
                ("AB", ["AB"], [["a", "A"], ["b", "B"]]),
            )
            if key in words
        },
    )
    doc = reformatted(
        "photo [AB].",
        {**profile_settings, "page_layout": "double_a5"},
        {"arcs": True, "phonemes": [{"sound": "f", "color": "369922"}]},
    )
    par = doc.paragraphs[0]
    assert par.text == "photo [AB]."
    assert not par._p.xpath(".//wp:anchor")
    spans = []
    for start in par._p.xpath('./w:bookmarkStart[starts-with(@w:name,"PEPArc_")]'):
        identifier = start.get(qn("w:id"))
        parts = []
        for sibling in start.itersiblings():
            if (
                sibling.tag == qn("w:bookmarkEnd")
                and sibling.get(qn("w:id")) == identifier
            ):
                break
            if sibling.tag == qn("w:r"):
                parts.extend(sibling.xpath("./w:t/text()"))
        spans.append("".join(parts))
    assert spans == ["pho", "to"]
    assert par.runs[0].text == "ph"
    assert str(par.runs[0].font.color.rgb) == "369922"
