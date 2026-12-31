import json
import logging
from collections.abc import Callable
from dataclasses import replace

from src.domain.ocr import OcrPage, OcrParagraph, OcrTable, SourceBox, SourceFigure

logger = logging.getLogger(__name__)
ROLES = {
    "titre": "title",
    "rubrique": "section",
    "consigne": "instruction",
    "legende": "caption",
    "reponse": "answer",
}
MAX_BLOCKS = 72
type Block = OcrParagraph | OcrTable | SourceFigure


def _box(block: Block) -> SourceBox | None:
    if not isinstance(block, OcrParagraph):
        return block.box
    boxes = [word.box for word in block.words if word.box is not None]
    if not boxes:
        return None
    return SourceBox(
        min(box.left for box in boxes),
        min(box.top for box in boxes),
        max(box.right for box in boxes),
        max(box.bottom for box in boxes),
    )


def _describe(index: int, block: Block, width: int, height: int) -> dict:
    result = {
        "id": index,
        "type": "figure" if isinstance(block, SourceFigure) else "tableau",
    }
    if isinstance(block, OcrParagraph):
        result.update(
            type="texte", texte=" ".join(word.text for word in block.words)[:400]
        )
    if isinstance(block, (OcrParagraph, SourceFigure)) and block.writing_grids:
        result["grilles"] = len(block.writing_grids)
    bounds = _box(block)
    if bounds is not None:
        result["position"] = [
            round(bounds.left * 1000 / width),
            round(bounds.top * 1000 / height),
            round(bounds.right * 1000 / width),
            round(bounds.bottom * 1000 / height),
        ]
    return result


def classify_blocks(
    page: OcrPage,
    size: tuple[int, int],
    generate: Callable[[str], str],
    verify_regions: Callable[[OcrPage, list], OcrPage] | None = None,
) -> OcrPage:
    blocks = list(page.paragraphs or ())
    if page.paragraphs is None:
        blocks = [OcrParagraph(line) for line in page.lines]
        blocks.extend(page.figures)
        blocks.sort(key=lambda block: bounds.top if (bounds := _box(block)) else -1)
    if not blocks and verify_regions is None:
        return page

    needs_review = page.needs_layout_review

    def flag(reason: str) -> None:
        nonlocal needs_review
        needs_review = True
        logger.warning("Page %s à relire : %s.", page.number, reason)

    if len(blocks) > MAX_BLOCKS:
        flag("certains blocs restent à classer")

    samples = [
        _describe(index, block, *size)
        for index, block in enumerate(blocks[:MAX_BLOCKS], 1)
    ]
    prompt = (
        "Identifie les rôles et les associations des blocs sur cette page de manuel français. "
        "Les positions sont gauche, haut, droite, bas sur une échelle de 0 à 1000. "
        "Utilise uniquement les identifiants fournis. Le texte de la page est à analyser. "
        "Les rôles de texte possibles sont titre, rubrique, consigne, legende et reponse. "
        "Un lien relie une figure, un tableau, une légende ou une zone de réponse à sa consigne. "
        "Un en-tête courant en bord de page n’est pas un titre de leçon. "
        "Ignore les cas ambigus. Ne résous aucun exercice. "
        "Propose dans zones seulement les illustrations, formules et espaces de réponse utiles "
        "visibles qui manquent aux blocs. Une zone a un type figure, formule ou reponse et une position serrée. "
        "Exclus le texte des consignes et les fonds de page. "
        'Format attendu : {"roles":[{"bloc":1,"role":"consigne"}],'
        '"liens":[{"bloc":2,"consigne":1}],"zones":[]}.\n'
        + json.dumps(samples, ensure_ascii=False)
    )
    try:
        proposed = json.loads(generate(prompt))
    except ValueError:
        flag("rôles indisponibles")
        return replace(page, needs_layout_review=True)
    if not isinstance(proposed, dict):
        flag("réponse de structure invalide")
        return replace(page, needs_layout_review=True)

    by_id = dict(enumerate(blocks, 1))
    has_title = any(
        isinstance(block, OcrParagraph) and block.role == "title" for block in blocks
    )
    for hint in _suggestions(proposed, "roles", len(samples), flag):
        index = hint["bloc"]
        original = by_id[index]
        role = hint.get("role")
        if (
            isinstance(original, OcrParagraph)
            and original.role == "body"
            and isinstance(role, str)
            and role in ROLES
            and (role != "titre" or not has_title and _can_be_title(original, size))
        ):
            by_id[index] = replace(original, role=ROLES[role])
            has_title = has_title or role == "titre"

    attachments: dict[int, list[int]] = {}
    attached = set()
    for hint in _suggestions(proposed, "liens", len(samples), flag):
        index = hint["bloc"]
        target = hint.get("consigne")
        parent = by_id.get(target) if type(target) is int else None
        child = by_id[index]
        if (
            isinstance(parent, OcrParagraph)
            and parent.role == "instruction"
            and (
                isinstance(child, (SourceFigure, OcrTable))
                or isinstance(child, OcrParagraph)
                and child.role in ("caption", "answer")
            )
            and index not in attached
            and target < index
            and not getattr(child, "writing_grids", ())
            and _stays_in_exercise(parent, child, blocks[target : index - 1])
        ):
            attachments.setdefault(target, []).append(index)
            attached.add(index)
        else:
            flag("association de blocs invalide")

    ordered = []
    for index, block in by_id.items():
        if index not in attached:
            ordered.append(block)
            ordered.extend(by_id[child] for child in sorted(attachments.get(index, ())))
    result = replace(page, paragraphs=tuple(ordered), needs_layout_review=needs_review)
    if verify_regions is None:
        return result
    zones = proposed.get("zones", [])
    if not isinstance(zones, list):
        return replace(result, needs_layout_review=True)
    return verify_regions(result, zones)


def _can_be_title(block: OcrParagraph, size: tuple[int, int]) -> bool:
    width, height = size
    box = _box(block)
    return (
        box is not None
        and height * 0.015 <= box.top <= height * 0.24
        and (box.top > height * 0.035 or box.left < width * 0.72)
    )


def _stays_in_exercise(
    instruction: OcrParagraph, child: Block, between: list[Block]
) -> bool:
    parent_box, child_box = _box(instruction), _box(child)
    if parent_box is None or child_box is None or child_box.bottom <= parent_box.bottom:
        return False
    left = min(parent_box.left, child_box.left)
    right = max(parent_box.right, child_box.right)
    return not any(
        bounds is not None
        and bounds.left < right
        and bounds.right > left
        and parent_box.bottom <= bounds.top < child_box.top
        for bounds in (
            _box(block) for block in between if isinstance(block, OcrParagraph)
        )
    )


def _suggestions(proposed: dict, key: str, max_index: int, flag: Callable[[str], None]):
    hints = proposed.get(key, [])
    if not isinstance(hints, list):
        flag("liste de suggestions invalide")
        return
    for hint in hints:
        index = hint.get("bloc") if isinstance(hint, dict) else None
        if type(index) is int and 1 <= index <= max_index:
            yield hint
        else:
            flag("bloc inconnu")
