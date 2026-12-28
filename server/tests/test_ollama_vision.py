import json
from base64 import b64decode
from io import BytesIO

import pytest
from PIL import Image

from src.adapters.ai import ollama_vision
from src.domain.ocr import OcrError, OcrPage, OcrWord, SourceBox


def _image(size: tuple[int, int] = (240, 260)) -> bytes:
    output = BytesIO()
    with Image.new("RGB", size, "white") as image:
        image.save(output, format="PNG")
    return output.getvalue()


def test_vision_request_uses_configured_loopback_port(monkeypatch):
    monkeypatch.setenv("PEP45_QWEN_PORT", "11436")
    monkeypatch.setenv("PEP45_QWEN_TIMEOUT_SECONDS", "360")

    class OllamaConnection:
        def open(self, request, timeout):
            assert request.full_url == "http://127.0.0.1:11436/api/generate"
            assert timeout == 360
            return BytesIO(b'{"response": "OK"}')

    monkeypatch.setattr(ollama_vision, "build_opener", lambda *_: OllamaConnection())
    assert ollama_vision._generate({}) == "OK"


@pytest.mark.parametrize("port", ["65536", "0", "example.net"])
def test_vision_request_rejects_an_invalid_port(monkeypatch, port):
    monkeypatch.setenv("PEP45_QWEN_PORT", port)
    with pytest.raises(OcrError, match="PEP45_QWEN_PORT"):
        ollama_vision._generate({})


def test_vision_request_accepts_explicit_reasoning_and_image_settings(monkeypatch):
    def generate(payload):
        assert payload["model"] == "qwen3.6:35b-a3b"
        assert payload["think"] is False
        with Image.open(BytesIO(b64decode(payload["images"][0]))) as image:
            assert image.size == (1100, 619)
        return '{"corrections": []}'

    monkeypatch.setattr(ollama_vision, "_generate", generate)
    review = ollama_vision.OllamaPageReviewer(
        "qwen3.6:35b-a3b", think=False, image_edge=1100
    )
    page = OcrPage(1, ((OcrWord("Texte", False),),))
    assert review(_image((1600, 900)), page) == page


def test_ollama_uses_the_same_context_for_visual_and_text_requests(monkeypatch):
    options = []

    class LocalConnection:
        def open(self, request, timeout):
            options.append(json.loads(request.data)["options"])
            return BytesIO(b'{"response":"OK"}')

    monkeypatch.setattr(ollama_vision, "build_opener", lambda *_: LocalConnection())
    ollama_vision._generate({"images": ["image"], "options": {"num_predict": 350}})
    ollama_vision._generate({"options": {"num_predict": 600}})
    assert options == [
        {"num_ctx": 8192, "num_predict": 350},
        {"num_ctx": 8192, "num_predict": 600},
    ]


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
