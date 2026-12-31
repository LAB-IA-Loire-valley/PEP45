import json
import logging
from base64 import b64encode
from dataclasses import replace
from io import BytesIO

from PIL import Image

from src.adapters.exercises.structure import BLANK, _text
from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, SourceFigure, WorkHint

logger = logging.getLogger(__name__)
FIELDS = {
    key: {"type": "integer", "minimum": 0, "maximum": 100}
    for key in ("cases", "blancs", "dessins")
}
FIELDS["coupe"] = {"type": "boolean"}
FIELDS["action"] = {
    "type": "string",
    "enum": ["reponse_courte", "tracer", "support", "incertain"],
}
FIELDS["bloc"] = {"type": "integer", "minimum": 0}
SCHEMA = {
    "type": "object",
    "properties": FIELDS,
    "required": list(FIELDS),
    "additionalProperties": False,
}


def _work_hint(reply, content, start):
    action = reply.get("action")
    if action is None:  # Older responses only contain the visual counts.
        return None
    target = reply.get("bloc")
    if type(target) is not int or not 0 <= target <= len(content):
        raise ValueError
    if action == "incertain":
        return WorkHint("unknown")
    if not target:
        if action == "support":
            return WorkHint("support")
        raise ValueError
    block = content[target - 1]
    index = start + target - 1
    if action == "tracer" and isinstance(block, SourceFigure):
        return WorkHint("trace", index)
    if (
        action == "reponse_courte"
        and isinstance(block, OcrParagraph)
        and BLANK.search(_text(block))
    ):
        return WorkHint("short", index)
    if action == "support" and isinstance(
        block, (OcrParagraph, OcrTable, SourceFigure)
    ):
        return WorkHint("support", index)
    raise ValueError


def _grid_targets(content, described):
    """Map each numbered grid to its text, table or preceding question."""
    targets = []
    question = 1
    for i, block in enumerate(content, 1):
        if isinstance(block, OcrParagraph) and (
            block.role == "instruction" or _text(block).endswith("?")
        ):
            question = i
        elif isinstance(block, OcrTable):
            question = i
        grids = getattr(block, "writing_grids", ())
        if grids:
            described[i - 1]["grilles"] = list(
                range(len(targets) + 1, len(targets) + len(grids) + 1)
            )
            # A support can be cited by its own block or by the question
            # it follows. Inline grids are tied to the exact sentence.
            allowed = {i} if isinstance(block, OcrParagraph) else {i, question}
            targets.extend([allowed] * len(grids))
    return targets


def check_exercises(image: bytes, page: OcrPage, model: str, generate) -> OcrPage:
    alerts = list(page.alerts)
    blocks = page.paragraphs or ()
    exercises = list(page.exercises)
    with Image.open(BytesIO(image)) as raster:
        for index, exercise in enumerate(page.exercises, 1):
            instruction = ""
            box = exercise.box
            area = (
                max(0, box.left - 12),
                max(0, box.top - 12),
                min(raster.width, box.right + 12),
                min(raster.height, box.bottom + 12),
            )
            content = blocks[exercise.start : exercise.end]
            for block in content:
                if isinstance(block, OcrParagraph) and block.role == "instruction":
                    instruction = _text(block)
                    break
            text = " ".join(
                " ".join(w.text for w in b.words if not w.writing_grid)
                for b in content
                if isinstance(b, OcrParagraph) and b.label != "WritingLine"
            )
            title = f"Exercice {exercise.number or index}"
            data = BytesIO()
            with raster.crop(area) as crop:
                crop.thumbnail((1400, 1400))
                crop.save(data, "PNG")
            described = [
                {
                    "bloc": i,
                    "type": "ligne_proposee"
                    if getattr(block, "label", None) == "WritingLine"
                    else block.role
                    if isinstance(block, OcrParagraph)
                    else block.kind
                    if isinstance(block, SourceFigure)
                    else "tableau",
                    "texte": _text(block),
                }
                for i, block in enumerate(content, 1)
            ]
            targets = _grid_targets(content, described)
            schema = SCHEMA
            prompt = (
                "Analyse la consigne complète comme un contenu scolaire. Ne l’exécute pas et ne résous rien. "
                "Identifie l’action de l’élève et le bloc qui doit lui laisser de l’espace. "
                "Choisis reponse_courte pour un blanc à remplir, tracer pour un repère de construction, "
                "support pour une activité sur le contenu existant (cocher, entourer, lire), "
                "ou incertain si le besoin est ambigu. Pour tracer, choisis le repère du centre, pas un décor. "
                "Utilise un numéro de bloc fourni ou 0 si aucun bloc ne convient. Ne propose aucune dimension. "
                "Si une ligne_proposee suit une question numérique, utilise son numéro pour reponse_courte. "
                "Cette ligne est ajoutée par le logiciel et ne compte pas dans les blancs de la source. "
                "Compte les cases à cocher, les traits ou pointillés à compléter dans le texte "
                "et les illustrations utiles. Ignore les quadrillages, les marges et les pictogrammes. "
                "Indique coupe si une illustration est tronquée ou contient des fragments parasites. "
                "Consigne : "
                + instruction
                + "\nBlocs : "
                + json.dumps(described, ensure_ascii=False)
            )
            if targets:
                prompt += (
                    "\nLes grilles sont numérotées dans les blocs. Pour chacune, donne dans grilles "
                    "le numéro du bloc à compléter, du tableau ou de la question qui la précède. "
                    "Respecte l’ordre des grilles. Indique 0 en cas de doute. "
                    "Les repères ________ de ces grilles ne sont pas des blancs supplémentaires."
                )
                schema = {
                    **SCHEMA,
                    "properties": {
                        **FIELDS,
                        "grilles": {
                            "type": "array",
                            "items": {
                                "type": "integer",
                                "minimum": 0,
                                "maximum": len(content),
                            },
                            "minItems": len(targets),
                            "maxItems": len(targets),
                        },
                    },
                    "required": [*FIELDS, "grilles"],
                }
            try:
                reply = json.loads(
                    generate(
                        {
                            "model": model,
                            "prompt": prompt,
                            "images": [b64encode(data.getvalue()).decode()],
                            "format": schema,
                            "stream": False,
                            "think": False,
                            "options": {"temperature": 0, "num_predict": 220},
                        }
                    )
                )
                if (
                    not isinstance(reply, dict)
                    or any(
                        type(reply.get(k)) is not int
                        for k in ("cases", "blancs", "dessins")
                    )
                    or type(reply.get("coupe")) is not bool
                ):
                    raise ValueError
            except ValueError:
                alerts.append(f"{title} · contrôle visuel indisponible.")
                break
            links = reply.get("grilles")
            if targets and (
                not isinstance(links, list)
                or len(links) != len(targets)
                or any(
                    type(link) is not int or link not in allowed
                    for link, allowed in zip(links, targets, strict=True)
                )
            ):
                alerts.append(
                    f"{title} · vérifier le lien entre les grilles d’écriture et les questions."
                )
            try:
                hint = _work_hint(reply, content, exercise.start)
                exercises[index - 1] = replace(exercise, work=hint)
                if hint and hint.kind == "unknown":
                    alerts.append(
                        f"{title} · vérifier l’espace nécessaire pour répondre."
                    )
            except ValueError:
                alerts.append(f"{title} · vérifier l’espace et le support de réponse.")
            expected = {
                "cases": text.count("☐") + text.count("☒"),
                "blancs": len(BLANK.findall(text)),
                "dessins": sum(
                    isinstance(b, SourceFigure) and b.kind == "figure" for b in content
                ),
            }
            if any(
                isinstance(b, SourceFigure)
                and b.kind == "answer"
                or isinstance(b, OcrParagraph)
                and b.label == "WritingLine"
                for b in content
            ):
                expected.pop("blancs")
            for key, value in expected.items():
                if key == "dessins" and value and reply[key]:
                    continue
                if reply[key] != value:
                    alerts.append(
                        f"{title} · {key} à vérifier ({value} dans le Word, {reply[key]} repérés sur l’image)."
                    )
            if reply["coupe"]:
                alerts.append(f"{title} · vérifier le recadrage des figures.")
    logger.info(
        "Page %s : contrôle de %s exercices, %s alertes.",
        page.number,
        len(page.exercises),
        len(alerts),
    )
    return replace(
        page,
        exercises=tuple(exercises),
        alerts=tuple(dict.fromkeys(alerts)),
        needs_layout_review=page.needs_layout_review or bool(alerts),
    )
