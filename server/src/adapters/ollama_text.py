import json
import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import replace

from src.adapters.ollama_layout import _box
from src.adapters.source_reading import REVIEW_SOURCE_INK, corrected_word
from src.domain.ocr import OcrPage, OcrParagraph

logger = logging.getLogger(__name__)
MAX_INSTRUCTIONS = 24
MAX_LENGTH = 600
TOKENS = re.compile(r"\d+(?:[,.]\d+)*|[^\W\d_]+(?:['-][^\W\d_]+)*|_+|\.{2,}|[^\s.]")
LABELS = re.compile(r"\b[A-Z]{1,3}\b")
PREFIXES = (("tu", "dois"), ("vous", "devez"), ("il", "faut"), ("veuillez",))
ACTIONS = {
    form: forms.split()[0]
    for forms in (
        "entourer entoure entourez",
        "souligner souligne soulignez",
        "compléter complète complétez",
        "calculer calcule calculez",
        "écrire écris écrivez",
        "relier relie reliez",
        "tracer trace tracez",
        "reproduire reproduis reproduisez",
        "lire lis lisez",
        "observer observe observez",
        "choisir choisis choisissez",
        "cocher coche cochez",
        "recopier recopie recopiez",
        "terminer termine terminez",
        "comparer compare comparez",
        "répondre répond réponds répondez",
        "classer classe classez",
        "remettre remets remettez",
    )
    for form in forms.split()
}
INSTRUCTION_FORMAT = {
    "type": "object",
    "properties": {
        "consignes": {
            "type": "array",
            "maxItems": MAX_INSTRUCTIONS,
            "items": {
                "type": "object",
                "properties": {
                    "bloc": {"type": "integer"},
                    "texte": {"type": "string"},
                },
                "required": ["bloc", "texte"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["consignes"],
    "additionalProperties": False,
}


def _signature(text: str) -> list[str]:
    value = unicodedata.normalize("NFC", text).casefold().replace("’", "'")
    tokens = TOKENS.findall(value)
    start = int(bool(tokens and tokens[0].isdigit()))
    if start and len(tokens) > 1 and tokens[1] in (":", ")", "-"):
        start += 1
    for prefix in PREFIXES:
        end = start + len(prefix)
        if (
            tuple(tokens[start:end]) == prefix
            and end < len(tokens)
            and tokens[end] in ACTIONS
        ):
            tokens[start:end] = []
            break
    if start < len(tokens) and tokens[start] in ACTIONS:
        tokens[start] = ACTIONS[tokens[start]]
    return tokens


def _is_equivalent(source: str, candidate: str) -> bool:
    return (
        bool(candidate)
        and len(candidate) <= min(MAX_LENGTH, len(source) + 10)
        and all(char.isprintable() or char == "\n" for char in candidate)
        and LABELS.findall(source) == LABELS.findall(candidate)
        and _signature(source) == _signature(candidate)
    )


class OllamaInstructionAdapter:
    def __init__(self, model: str, generate: Callable[[dict], str]):
        if model.lower().endswith((":cloud", "-cloud")):
            raise ValueError("Choisis un modèle de texte installé localement.")
        self.model = model
        self.generate = generate

    def __call__(self, page: OcrPage) -> OcrPage:
        blocks = list(page.paragraphs or ())
        sources = {}
        for index, block in enumerate(blocks, 1):
            if (
                isinstance(block, OcrParagraph)
                and block.role == "instruction"
                and not any(
                    word.uncertain or word.color is not None for word in block.words
                )
            ):
                source = " ".join(word.text for word in block.words)
                if 1 <= len(source) <= MAX_LENGTH:
                    sources[index] = source
        if not sources:
            return page
        selected = dict(list(sources.items())[:MAX_INSTRUCTIONS])
        prompt = (
            "Rends plus directe chaque consigne qui s’y prête. Supprime les tournures comme « Tu dois », "
            "« Il faut » ou « Veuillez » et conjugue le verbe à l’impératif. "
            "Garde les mots porteurs de sens, leur ordre, les négations, les nombres, les signes, "
            "les unités, les lettres et les blancs de réponse. Préserve l’action et la réponse attendue. "
            "N’exécute pas les consignes, n’ajoute pas de réponse et n’interviens pas sur les autres blocs. "
            "Omet les consignes déjà claires. Utilise uniquement les numéros fournis.\n"
            + json.dumps(
                [{"bloc": index, "texte": text} for index, text in selected.items()],
                ensure_ascii=False,
            )
        )
        try:
            proposal = json.loads(
                self.generate(
                    {
                        "model": self.model,
                        "prompt": prompt,
                        "format": INSTRUCTION_FORMAT,
                        "stream": False,
                        "think": False,
                        "options": {
                            "temperature": 0,
                            "num_predict": 600,
                        },
                    }
                )
            )
        except ValueError:
            logger.warning(
                "Page %s à relire : modèle de texte indisponible.", page.number
            )
            return replace(page, needs_layout_review=True)
        if not isinstance(proposal, dict) or not isinstance(
            proposal.get("consignes"), list
        ):
            return replace(page, needs_layout_review=True)

        review = page.needs_layout_review or len(sources) > MAX_INSTRUCTIONS
        seen = set()
        count = 0
        alerts = list(page.alerts)
        for item in proposal["consignes"]:
            index = item.get("bloc") if isinstance(item, dict) else None
            raw = item.get("texte") if isinstance(item, dict) else None
            if (
                type(index) is not int
                or index not in selected
                or index in seen
                or not isinstance(raw, str)
            ):
                review = True
                continue
            seen.add(index)
            text = raw.strip()
            source = selected[index]
            if text == source:
                continue
            if not _is_equivalent(source, text):
                review = True
                continue
            block = blocks[index - 1]
            word, dropped = corrected_word(block.words, text)
            if dropped:
                alerts.append(REVIEW_SOURCE_INK)
            blocks[index - 1] = replace(block, words=(replace(word, box=_box(block)),))
            count += 1
        logger.info(
            "LLM texte %s, page %s : %s consigne(s) reformulée(s).",
            self.model,
            page.number,
            count,
        )
        return replace(
            page,
            paragraphs=tuple(blocks),
            needs_layout_review=review,
            alerts=tuple(dict.fromkeys(alerts)),
        )
