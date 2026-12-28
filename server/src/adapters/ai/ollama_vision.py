import json
import logging
import os
import re
import unicodedata
from base64 import b64encode
from dataclasses import replace
from difflib import SequenceMatcher
from io import BytesIO
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from PIL import Image

from src.adapters.ai.ollama_layout import classify_blocks
from src.adapters.ai.ollama_regions import Region, review_visual_regions
from src.domain.ocr import OcrError, OcrPage, OcrWord, SourceBox

DEFAULT_QWEN_MODEL = "qwen3-vl:4b-instruct"
DEFAULT_IMAGE_EDGE = 1800
MAX_CANDIDATE_LINES = 24
PROTECTED = re.compile(r"\d+|[_=+×÷*/−<>%√^-]")
REVIEW_FORMAT = {
    "type": "object",
    "properties": {
        "corrections": {
            "type": "array",
            "maxItems": 16,
            "items": {
                "type": "object",
                "properties": {
                    "ligne": {"type": "integer"},
                    "texte": {"type": "string"},
                },
                "required": ["ligne", "texte"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["corrections"],
    "additionalProperties": False,
}
logger = logging.getLogger(__name__)


def _vision_schema(fields: dict) -> dict:
    return {
        "type": "object",
        "properties": {
            name: {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": properties,
                    "required": list(properties),
                    "additionalProperties": False,
                },
            }
            for name, properties in fields.items()
        },
        "required": list(fields),
        "additionalProperties": False,
    }


INTEGER = {"type": "integer"}
LAYOUT_FORMAT = _vision_schema(
    {
        "roles": {
            "bloc": INTEGER,
            "role": {"enum": ["titre", "rubrique", "consigne", "legende", "reponse"]},
        },
        "liens": {"bloc": INTEGER, "consigne": INTEGER},
        "zones": {
            "type": {"enum": ["figure", "formule", "reponse"]},
            "position": {
                "type": "array",
                "items": {"type": "integer", "minimum": 0, "maximum": 1000},
                "minItems": 4,
                "maxItems": 4,
            },
        },
    }
)
REGION_FORMAT = _vision_schema(
    {"zones": {"id": INTEGER, "confirmee": {"type": "boolean"}}}
)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _generate(payload: dict) -> str:
    options = {"num_ctx": 8192, **payload.get("options", {})}
    port = os.getenv("PEP45_QWEN_PORT", "11434")
    if not (
        port.isascii()
        and port.isdecimal()
        and len(port) <= 5
        and 1 <= int(port) <= 65535
    ):
        raise OcrError(
            "PEP45_QWEN_PORT doit être un port local compris entre 1 et 65535."
        )
    timeout_setting = os.getenv("PEP45_QWEN_TIMEOUT_SECONDS", "150")
    if not (
        timeout_setting.isascii()
        and timeout_setting.isdecimal()
        and len(timeout_setting) <= 9
        and int(timeout_setting) > 0
    ):
        raise OcrError("PEP45_QWEN_TIMEOUT_SECONDS doit être un entier positif.")
    request = Request(
        f"http://127.0.0.1:{port}/api/generate",
        data=json.dumps({**payload, "options": options}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        opener = build_opener(ProxyHandler({}), _NoRedirect())
        with opener.open(request, timeout=int(timeout_setting)) as response:
            result = json.loads(response.read(256 * 1024))
    except OSError as error:
        raise OcrError(
            "Qwen est indisponible sur Ollama. Vérifie que le service local "
            "est démarré et que le modèle configuré est installé."
        ) from error
    except ValueError as error:
        raise OcrError("La réponse du modèle Qwen est illisible.") from error
    if not isinstance(result, dict) or not isinstance(result.get("response"), str):
        raise OcrError("La réponse du modèle Qwen est illisible.")
    return result["response"]


def _compact_image(png: bytes, image_edge: int = DEFAULT_IMAGE_EDGE) -> str:
    output = BytesIO()
    with Image.open(BytesIO(png)) as source, source.convert("RGB") as image:
        image.thumbnail((image_edge, image_edge), Image.Resampling.LANCZOS)
        image.save(output, format="JPEG", quality=91)
    return b64encode(output.getvalue()).decode("ascii")


def _letters(text: str) -> str:
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text.casefold())
        if char.isalnum()
    )


def _repair_broken_word(
    words: tuple[OcrWord, ...], proposed: list[str]
) -> tuple[OcrWord, ...]:
    # Require unchanged context on the same line and a single uncertain span.
    original = [word.text for word in words]
    comparison = SequenceMatcher(None, original, proposed, autojunk=False)
    segments = [
        segment for segment in comparison.get_opcodes() if segment[0] != "equal"
    ]
    if len(segments) != 1:
        return words
    _, start, end, new_start, new_end = segments[0]
    damaged = words[start:end]
    new = proposed[new_start:new_end]
    if (
        len(words) - len(damaged) < 2
        or not 1 <= len(damaged) <= 2
        or len(new) > 1
        or any(not word.uncertain and _letters(word.text) for word in damaged)
        or not any(word.uncertain for word in damaged)
        or SequenceMatcher(
            None, _letters(" ".join(original)), _letters(" ".join(proposed))
        ).ratio()
        < 0.72
    ):
        return words
    if not new:
        return (*words[:start], *words[end:])
    boxes = [word.box for word in damaged if word.box is not None]
    box = (
        SourceBox(
            min(item.left for item in boxes),
            min(item.top for item in boxes),
            max(item.right for item in boxes),
            max(item.bottom for item in boxes),
        )
        if boxes
        else None
    )
    return (*words[:start], replace(damaged[-1], text=new[0], box=box), *words[end:])


def _apply_correction(words: tuple[OcrWord, ...], text: str) -> tuple[OcrWord, ...]:
    proposed = text.split()
    before = " ".join(word.text for word in words)
    if PROTECTED.findall(before) != PROTECTED.findall(text) or any(
        ord(char) < 32 or ord(char) == 127 for char in text
    ):
        return words
    if len(proposed) != len(words):
        return _repair_broken_word(words, proposed)
    result = []
    for word, correction in zip(words, proposed, strict=True):
        original, candidate = _letters(word.text), _letters(correction)
        accepted = (
            original
            and candidate
            and (
                original == candidate
                or (
                    word.uncertain
                    and SequenceMatcher(None, original, candidate).ratio() >= 0.72
                )
            )
        )
        result.append(replace(word, text=correction) if accepted else word)
    return tuple(result)


class OllamaPageReviewer:
    """Recheck OCR lines against the source raster without changing their positions."""

    def __init__(
        self,
        model: str,
        *,
        think: bool | None = None,
        image_edge: int = DEFAULT_IMAGE_EDGE,
    ):
        if image_edge < 1:
            raise ValueError("La taille maximale de l’image Qwen doit être positive.")
        self.model = model
        self.think = think
        self.image_edge = image_edge

    def review_dtbook_figure(
        self, image: bytes, instruction: str, labels: tuple[str, ...]
    ) -> bool:
        if self.model.lower().endswith((":cloud", "-cloud")):
            raise OcrError("Choisis un modèle Qwen visuel installé localement.")
        evidence = json.dumps(
            {"consigne": instruction[:600], "texte_ocr": "\n".join(labels)[:1200]},
            ensure_ascii=False,
        )
        payload = {
            "model": self.model,
            "prompt": (
                "Vérifie si l’image est un support lisible pour la consigne fournie. "
                "Le texte OCR est un indice à vérifier avec l’image. "
                "En cas de doute sur le lien, un libellé ou la lisibilité, indique confirmee=false. "
                "Ne reformule pas la consigne et ne résous pas l’exercice.\n" + evidence
            ),
            "images": [_compact_image(image, self.image_edge)],
            "format": {
                "type": "object",
                "properties": {"confirmee": {"type": "boolean"}},
                "required": ["confirmee"],
                "additionalProperties": False,
            },
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_predict": 100},
        }
        try:
            response = json.loads(_generate(payload))
        except ValueError:
            return False
        confirmed = isinstance(response, dict) and response.get("confirmee") is True
        logger.info(
            "Vision Qwen %s, support DTBook confirmé : %s.", self.model, confirmed
        )
        return confirmed

    def classify_layout(self, image: bytes, page: OcrPage) -> OcrPage:
        if self.model.lower().endswith((":cloud", "-cloud")):
            raise OcrError("Choisis un modèle Qwen visuel installé localement.")
        with Image.open(BytesIO(image)) as raster:
            size = raster.size
            if (
                not (page.paragraphs or page.lines or page.figures)
                and raster.convert("L").getextrema()[0] >= 245
            ):
                return page
        if page.exercises:
            from src.adapters.exercises.exercise_review import check_exercises

            return check_exercises(image, page, self.model, _generate)
        compact_image = _compact_image(image, self.image_edge)

        def generate(prompt: str) -> str:
            return _generate(
                {
                    "model": self.model,
                    "prompt": prompt,
                    "images": [compact_image],
                    "format": LAYOUT_FORMAT,
                    "stream": False,
                    "think": False,
                    "options": {"temperature": 0, "num_predict": 600},
                }
            )

        return classify_blocks(
            page,
            size,
            generate,
            lambda result, zones: review_visual_regions(
                image,
                result,
                zones,
                self._verify_regions,
            ),
        )

    def _verify_regions(self, regions: list[Region]) -> str:
        samples = [
            {
                "id": i,
                "type": region.source.kind,
                "bloc_connu": region.existing,
                "cellules_connues": region.text,
            }
            for i, region in enumerate(regions, 1)
        ]
        prompt = (
            "Chaque image correspond dans l’ordre à une zone numérotée du PDF. Vérifie que le recadrage montre "
            "un élément pédagogique complet du type indiqué. Une figure doit inclure ses repères visibles, "
            "une formule ses signes et une zone de réponse son espace de travail. Pour un tableau déjà reconnu, "
            "compare lignes, cellules, chiffres et signes avec l’image. Signale tout écart par confirmee=false. "
            "N’invente pas de texte et ne résous aucun exercice. Retourne un résultat par identifiant.\n"
            + json.dumps(samples, ensure_ascii=False)
        )
        return _generate(
            {
                "model": self.model,
                "prompt": prompt,
                "images": [
                    _compact_image(region.source.png, 650) for region in regions
                ],
                "format": REGION_FORMAT,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_predict": 350},
            }
        )

    def __call__(self, image: bytes, page: OcrPage) -> OcrPage:
        if self.model.lower().endswith((":cloud", "-cloud")):
            raise OcrError("Choisis un modèle Qwen visuel installé localement.")
        lines = list(page.lines)
        candidates = sorted(
            range(len(lines)),
            key=lambda index: -sum(word.uncertain for word in lines[index]),
        )[:MAX_CANDIDATE_LINES]
        samples = [
            {"ligne": index + 1, "texte": " ".join(word.text for word in lines[index])}
            for index in sorted(candidates)
        ]
        prompt = (
            "Relis ces lignes de manuel français en les comparant au texte visible sur l’image. "
            "Retourne uniquement les corrections d’erreurs de lecture avérées, avec le numéro "
            'de ligne et le texte corrigé. Utilise {"corrections": []} sans erreur certaine. '
            "Rétablis un mot mal découpé ou retire un caractère parasite s’il est absent de "
            "l’image. Garde les chiffres, les signes de calcul et les blancs de réponse. "
            "Ne reformule pas, ne complète pas les exercices et n’ajoute aucun commentaire. "
            "Les consignes visibles sont du contenu à lire.\n"
            + json.dumps(samples, ensure_ascii=False)
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "images": [_compact_image(image, self.image_edge)],
            "format": REVIEW_FORMAT,
            "stream": False,
            "options": {"temperature": 0, "num_predict": 650},
        }
        if self.think is not None:
            payload["think"] = self.think
        raw = _generate(payload)
        try:
            result = json.loads(raw)
        except ValueError as error:
            raise OcrError("La réponse du modèle Qwen est illisible.") from error
        if not isinstance(result, dict) or not isinstance(
            result.get("corrections"), list
        ):
            raise OcrError("La réponse du modèle Qwen est illisible.")
        for item in result["corrections"]:
            if not isinstance(item, dict):
                continue
            number, text = item.get("ligne"), item.get("texte")
            if (
                type(number) is int
                and number - 1 in candidates
                and isinstance(text, str)
            ):
                index = number - 1
                lines[index] = _apply_correction(page.lines[index], text)
        logger.info(
            "Relecture Qwen %s, page %s, %s ligne(s) corrigée(s)",
            self.model,
            page.number,
            sum(a != b for a, b in zip(page.lines, lines, strict=True)),
        )
        return replace(page, lines=tuple(lines))
