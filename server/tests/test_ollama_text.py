import json

import pytest

from src.adapters.ai.ollama_text import OllamaInstructionAdapter
from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceBox


@pytest.mark.parametrize(
    "proposed,accepted",
    [
        ("Entoure les 3 mots soulignés : ___", True),
        ("Souligne les 3 mots soulignés : ___", False),
        ("Entoure les 4 mots soulignés : ___", False),
        ("Entoure les 3 mots soulignés.", False),
        ("N’entoure pas les 3 mots soulignés : ___", False),
        ("Entoure les 3 mots : ___", False),
    ],
)
def test_text_model_only_applies_a_supported_equivalent_instruction(proposed, accepted):
    source = "Tu dois entourer les 3 mots soulignés : ___"
    bounds = SourceBox(10, 20, 220, 40)
    instruction = OcrParagraph((OcrWord(source, False, bounds),), "instruction")
    body = OcrParagraph((OcrWord("Un texte à lire.", False),))
    page = OcrPage(1, (), paragraphs=(body, instruction))

    def generate(payload):
        assert "images" not in payload
        assert payload["model"] == "qwen-local"
        assert json.loads(payload["prompt"].splitlines()[-1]) == [
            {"bloc": 2, "texte": source}
        ]
        return json.dumps({"consignes": [{"bloc": 2, "texte": proposed}]})

    result = OllamaInstructionAdapter("qwen-local", generate)(page)
    assert result.paragraphs[0] == body
    assert result.paragraphs[1].words[0].text == (proposed if accepted else source)
    assert result.paragraphs[1].words[0].box == bounds
    assert result.needs_layout_review is not accepted


def test_text_model_cannot_rewrite_an_unidentified_block():
    body = OcrParagraph((OcrWord("Tu dois entourer les mots.", False),))
    page = OcrPage(1, (), paragraphs=(body,))
    assert (
        OllamaInstructionAdapter(
            "qwen-local", lambda _: pytest.fail("appel inattendu")
        )(page)
        == page
    )


@pytest.mark.parametrize(
    ("source", "changed"),
    [
        ("Tu dois écrire 12 mWh.", "Écris 12 MWh."),
        ("Tu dois écrire .5 cm.", "Écris 5 cm."),
        ("Tu dois écrire À.", "Écris à."),
        ("Tu dois écrire 12 cm.", "Écris\n12 cm."),
    ],
)
def test_text_model_preserves_case_punctuation_and_line_breaks(source, changed):
    page = OcrPage(
        1, (), paragraphs=(OcrParagraph((OcrWord(source, False),), "instruction"),)
    )
    adapter = OllamaInstructionAdapter(
        "qwen-local",
        lambda _: json.dumps({"consignes": [{"bloc": 1, "texte": changed}]}),
    )
    result = adapter(page)
    assert result.needs_layout_review
    assert result.paragraphs == page.paragraphs
