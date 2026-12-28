import json
from io import BytesIO

from PIL import Image, ImageDraw

from src.adapters.ai import ollama_vision
from src.adapters.ai.ollama_layout import classify_blocks
from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceBox, SourceFigure


def test_qwen_can_link_a_known_figure_to_an_instruction(monkeypatch, caplog):
    def generate(payload):
        assert payload["model"] == "qwen-local"
        blocks = json.loads(payload["prompt"].splitlines()[-1])
        if blocks[0].get("bloc_connu"):
            return '{"zones": [{"id": 1, "confirmee": true}]}'
        assert blocks[1]["texte"] == "Trace le segment de 9 cm."
        assert blocks[3]["type"] == "figure"
        return json.dumps(
            {
                "roles": [
                    {"bloc": 2, "role": "consigne"},
                    {"bloc": 99, "role": "titre"},
                ],
                "liens": [{"bloc": 4, "consigne": 2}],
            }
        )

    monkeypatch.setattr(ollama_vision, "_generate", generate)
    source = BytesIO()
    Image.new("RGB", (300, 400), "white").save(source, format="PNG")
    title = OcrParagraph(
        (OcrWord("Mesures", False, SourceBox(15, 20, 85, 40)),), "title"
    )
    instruction = OcrParagraph(
        (OcrWord("Trace le segment de 9 cm.", False, SourceBox(15, 60, 200, 80)),)
    )
    aside = OcrParagraph((OcrWord("Rappel", False, SourceBox(230, 82, 285, 96)),))
    figure = SourceFigure(SourceBox(15, 105, 200, 200), source.getvalue(), 95)
    page = OcrPage(1, (), paragraphs=(title, instruction, aside, figure))

    result = ollama_vision.OllamaPageReviewer("qwen-local").classify_layout(
        source.getvalue(), page
    )

    assert result.paragraphs == (
        title,
        OcrParagraph(instruction.words, "instruction"),
        figure,
        aside,
    )
    assert "bloc inconnu" in caplog.text
    assert result.needs_layout_review


def test_running_header_in_the_corner_does_not_become_a_lesson_title():
    header = OcrParagraph((OcrWord("Activités", False, SourceBox(235, 8, 290, 19)),))
    page = OcrPage(2, (), paragraphs=(header,))

    result = classify_blocks(
        page, (300, 400), lambda _: '{"roles": [{"bloc": 1, "role": "titre"}]}'
    )

    assert result.paragraphs == (header,)


def test_model_cannot_move_a_figure_across_another_exercise():
    first = OcrParagraph((OcrWord("Écris.", False, SourceBox(15, 20, 75, 38)),))
    second = OcrParagraph((OcrWord("Complète.", False, SourceBox(15, 75, 88, 96)),))
    figure = SourceFigure(SourceBox(15, 110, 150, 190), b"figure", 80)
    page = OcrPage(1, (), paragraphs=(first, second, figure))

    result = classify_blocks(
        page,
        (300, 400),
        lambda _: (
            '{"roles": [{"bloc": 1, "role": "consigne"}], "liens": [{"bloc": 3, "consigne": 1}]}'
        ),
    )

    assert result.paragraphs == (
        OcrParagraph(first.words, "instruction"),
        second,
        figure,
    )
    assert result.needs_layout_review


def test_vision_recovers_only_a_verified_bounded_source_figure(monkeypatch):
    canvas = Image.new("RGB", (300, 400), "white")
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((50, 100, 150, 178), outline="black", width=4)
    draw.rectangle((50, 230, 150, 290), outline="black", width=4)
    buffer = BytesIO()
    canvas.save(buffer, "PNG")
    instruction = OcrParagraph(
        (OcrWord("Observe les figures.", False, SourceBox(35, 40, 175, 66)),),
        "instruction",
    )
    page = OcrPage(1, (), paragraphs=(instruction,))
    requests = []

    def generate(payload):
        requests.append(payload)
        if len(requests) == 1:
            return json.dumps(
                {
                    "roles": [],
                    "liens": [],
                    "zones": [
                        {"type": "figure", "position": [130, 225, 550, 470]},
                        {"type": "figure", "position": [130, 550, 550, 750]},
                        {"type": "figure", "position": [0, 0, 1000, 1000]},
                        {"type": "figure", "position": [100, 90, 600, 200]},
                    ],
                }
            )
        assert len(payload["images"]) == 2
        return (
            '{"zones": [{"id": 1, "confirmee": true}, {"id": 2, "confirmee": false}]}'
        )

    monkeypatch.setattr(ollama_vision, "_generate", generate)
    result = ollama_vision.OllamaPageReviewer("qwen-local").classify_layout(
        buffer.getvalue(), page
    )

    (figure,) = result.figures
    assert figure.box == SourceBox(39, 90, 165, 188)
    assert result.paragraphs == (instruction, figure)
    with Image.open(BytesIO(figure.png)) as actual:
        assert actual.tobytes() == canvas.crop((39, 90, 165, 188)).tobytes()
    assert result.needs_layout_review
