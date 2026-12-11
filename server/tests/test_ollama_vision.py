import json
from base64 import b64decode
from io import BytesIO

import pytest
from PIL import Image

from src.adapters import ollama_vision
from src.domain.ocr import OcrError, OcrPage, OcrWord, SourceBox


def _image() -> bytes:
    output = BytesIO()
    with Image.new("RGB", (240, 260), "white") as image:
        image.save(output, format="PNG")
    return output.getvalue()


def test_local_model_corrections_keep_the_word_positions_and_exercise_values(
    monkeypatch,
):
    def generate(payload):
        assert payload["model"] == "qwen3-vl:4b-instruct"
        assert payload["stream"] is False
        assert "Ce chat a fain." in payload["prompt"]
        with Image.open(BytesIO(b64decode(payload["images"][0]))) as image:
            assert image.size == (240, 260)
        return json.dumps(
            {
                "corrections": [
                    {"ligne": 1, "texte": "Ce chat a faim."},
                    {"ligne": 2, "texte": "Calcule 4 + 9."},
                    {"ligne": 3, "texte": "Vérifie tout ce texte."},
                ]
            }
        )

    monkeypatch.setattr(ollama_vision, "_generate", generate)
    position = SourceBox(12, 14, 58, 36)
    source = OcrPage(
        1,
        (
            (
                OcrWord("Ce", False),
                OcrWord("chat", False),
                OcrWord("a", False),
                OcrWord("fain.", True, position),
            ),
            tuple(OcrWord(word, True) for word in "Calcule 4 + 7.".split()),
            tuple(OcrWord(word, False) for word in "Lis tout ce texte.".split()),
        ),
    )
    reviewed = ollama_vision.OllamaPageReviewer("qwen3-vl:4b-instruct")(
        _image(), source
    )
    assert reviewed.lines[0][-1] == OcrWord("faim.", True, position)
    assert reviewed.lines[1:] == source.lines[1:]


def test_invalid_local_model_response_fails_explicitly(monkeypatch):
    monkeypatch.setattr(ollama_vision, "_generate", lambda _: "relecture indisponible")
    source = OcrPage(1, ((OcrWord("mot", True),),))
    with pytest.raises(OcrError, match="réponse du modèle"):
        ollama_vision.OllamaPageReviewer("qwen3-vl:4b-instruct")(_image(), source)


def test_model_can_repair_a_broken_token_beside_unchanged_words(monkeypatch):
    monkeypatch.setattr(
        ollama_vision,
        "_generate",
        lambda _: json.dumps(
            {
                "corrections": [
                    {"ligne": 1, "texte": "Reproduis les cercles."},
                    {"ligne": 2, "texte": "ESPACE ET GÉOMÉTRIE"},
                ]
            }
        ),
    )
    a, b = SourceBox(12, 14, 26, 36), SourceBox(32, 16, 45, 37)
    source = OcrPage(
        1,
        (
            (
                OcrWord("@", False, a),
                OcrWord("ru", True, b),
                OcrWord("les", False),
                OcrWord("cercles.", False),
            ),
            (
                OcrWord("ESPACE", False),
                OcrWord("ET", False),
                OcrWord("GÉOMÉTRIE", False),
                OcrWord("D", True),
            ),
        ),
    )
    reviewed = ollama_vision.OllamaPageReviewer("qwen3-vl:4b-instruct")(
        _image(), source
    )
    assert reviewed.lines[0] == (
        OcrWord("Reproduis", True, SourceBox(12, 14, 45, 37)),
        *source.lines[0][2:],
    )
    assert reviewed.lines[1] == source.lines[1][:-1]
