"""Use the local text model only for unresolved word boundaries."""

import json
from dataclasses import replace

from src.adapters.ai.ollama_layout import _box
from src.adapters.exercises.structure import _text_with_emphasis
from src.adapters.reading.spacing import boundaries, with_boundaries
from src.domain.ocr import OcrParagraph

SCHEMA = {
    "type": "object",
    "properties": {
        "choix": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "bloc": {"type": "integer"},
                    "espaces": {"type": "array", "items": {"type": "integer"}},
                    "incertain": {"type": "boolean"},
                },
                "required": ["bloc", "espaces", "incertain"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["choix"],
    "additionalProperties": False,
}


def _samples(blocks):
    samples = {}
    instruction = ""
    for index, block in enumerate(blocks, 1):
        if not isinstance(block, OcrParagraph):
            continue
        text = " ".join(w.text for w in block.words)
        if block.role == "instruction":
            instruction = text
        if not block.spacing_hint or block.writing_grids or len(text) > 600:
            continue
        options = sorted(
            boundaries(text).keys() ^ boundaries(block.spacing_hint).keys()
        )
        if options:
            samples[index] = {
                "bloc": index,
                "consigne": instruction[:600],
                "pdf": text,
                "surya": block.spacing_hint,
                "positions": options,
            }
        if len(samples) == 12:
            break
    return samples


def _choices(data, samples):
    if (
        not isinstance(data, dict)
        or set(data) != {"choix"}
        or not isinstance(data["choix"], list)
    ):
        return {}
    choices = {}
    seen = set()
    for item in data["choix"]:
        if not isinstance(item, dict) or set(item) != {"bloc", "espaces", "incertain"}:
            return {}
        index, positions = item["bloc"], item["espaces"]
        if type(index) is not int or index not in samples or index in seen:
            return {}
        seen.add(index)
        if item["incertain"] is not False or not isinstance(positions, list):
            continue
        if any(
            type(p) is not int or p not in samples[index]["positions"]
            for p in positions
        ):
            continue
        if positions != sorted(set(positions)):
            continue
        choices[index] = set(positions)
    return choices


def _ask(samples, model, generate):
    prompt = (
        "Compare les deux lectures de chaque bloc. La consigne sert de contexte. "
        "Ne réponds pas à l’exercice. La liste positions contient les seuls emplacements discutés, "
        "numérotés par le nombre de caractères non blancs qui les précèdent. "
        "Dans espaces, renvoie uniquement les positions où il faut un espace. "
        "Les autres positions seront jointes. Si les deux lectures sont possibles, indique incertain. "
        "Ne change aucun caractère.\n"
        + json.dumps(list(samples.values()), ensure_ascii=False)
    )
    try:
        data = json.loads(
            generate(
                {
                    "model": model,
                    "prompt": prompt,
                    "format": SCHEMA,
                    "stream": False,
                    "think": False,
                    "options": {"temperature": 0, "num_predict": 600},
                }
            )
        )
    except ValueError:
        return {}
    return _choices(data, samples)


def resolve_spacing(page, model, generate):
    blocks = list(page.paragraphs or ())
    samples = _samples(blocks)
    choices = _ask(samples, model, generate) if samples else {}
    alerts = list(page.alerts)
    for index, block in enumerate(blocks, 1):
        if not isinstance(block, OcrParagraph) or not block.spacing_hint:
            continue
        blocks[index - 1] = replace(block, spacing_hint=None)
        if index not in choices:
            alerts.append(f"Bloc {index} · vérifier les espaces entre les mots.")
            continue
        text = samples[index]["pdf"]
        positions = boundaries(text)
        for position in samples[index]["positions"]:
            if position in choices[index]:
                positions[position] = " "
            else:
                positions.pop(position, None)
        corrected = with_boundaries(text, positions)
        if corrected != text:
            words = _text_with_emphasis(corrected, block.words, _box(block))
            blocks[index - 1] = replace(block, words=words, spacing_hint=None)
    return replace(
        page,
        paragraphs=tuple(blocks),
        alerts=tuple(alerts),
        needs_layout_review=page.needs_layout_review or len(alerts) > len(page.alerts),
    )
