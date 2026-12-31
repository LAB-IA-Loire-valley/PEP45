"""Bind native PDF objects to visual regions before ordering a worksheet."""

import re
from dataclasses import replace
from io import BytesIO

from PIL import Image

from src.adapters.ai.ollama_layout import Block, _box
from src.adapters.ai.surya_reader import _figure
from src.adapters.exercises.visual_supports import preserve_framed_supports
from src.adapters.exercises.writing_spaces import preserve_writing_grids
from src.adapters.pdf.pdf_heading import printed_footer_label
from src.adapters.pdf.pdf_native import NativeLayer
from src.adapters.reading.source_reading import (
    REVIEW_SOURCE_INK,
    align_spans,
    read_raster_styles,
    slice_spans,
)
from src.adapters.reading.spacing import reconcile_spaces
from src.domain.ocr import (
    Exercise,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceBox,
    SourceFigure,
)

PROBLEM = re.compile(r"^(?:probl[èe]me|exercice|activité)\s*(\d+)\b", re.I)
INSTRUCTION = re.compile(
    r"^(?:\d+[.)]?\s+)?(?:coche|trace|termine|reproduis|complète|barre|calcule|écris|entoure|relie|colorie|range|utilise|observe|place|recopie|mets|remets|lis|résous|effectue|réponds|tu dois|il faut)\b",
    re.I,
)
BLANK = re.compile(r"_{2,}|\.{3,}|…+")
SHORT_QUESTION = re.compile(
    r"\b(?:combien|quel(?:le)?\s+(?:quantité|nombre|longueur|distance|taille|masse|volume|prix|durée|heure|mesure))\b[^?]*\?\s*$",
    re.I,
)


def _inside(box: SourceBox, zone: SourceBox) -> bool:
    return (
        zone.left * 2 <= box.left + box.right <= zone.right * 2
        and zone.top * 2 <= box.top + box.bottom <= zone.bottom * 2
    )


def _text(block: Block) -> str:
    return (
        " ".join(w.text for w in block.words) if isinstance(block, OcrParagraph) else ""
    )


def _rows(words: list[OcrWord]):
    lines = []
    # Establish lines with the tallest fragments first. Bullets and full stops
    # have a much smaller ink box even when they share the baseline.
    for word in sorted(words, key=lambda item: -(item.box.bottom - item.box.top)):
        box = word.box
        center = (box.top + box.bottom) / 2
        nearby = [
            (abs((row[0].box.top + row[0].box.bottom) / 2 - center), index)
            for index, row in enumerate(lines)
            if row[0].box.top <= center <= row[0].box.bottom
            and min(box.bottom, row[0].box.bottom) - max(box.top, row[0].box.top)
            >= (box.bottom - box.top) / 2
        ]
        if nearby:
            lines[min(nearby)[1]].append(word)
        else:
            lines.append([word])
    return [
        sorted(row, key=lambda w: w.box.left)
        for row in sorted(lines, key=lambda row: row[0].box.top + row[0].box.bottom)
    ]


def _fluence_counters(zones, boxes, words, remaining):
    if not any(
        re.search(r"\b(?:lecture par niveau|lecture de fluence)\b", _text(zone), re.I)
        for zone in zones
    ):
        return ()
    lines = [
        box
        for zone, box in zip(zones, boxes, strict=True)
        if box and isinstance(zone, OcrParagraph) and len(_text(zone).split()) >= 9
    ]
    columns = []
    for index in sorted(remaining, key=lambda i: words[i].box.top):
        word = words[index]
        if not re.fullmatch(r"[1-9][0-9]{0,2}", word.text):
            continue
        box = word.box
        height = box.bottom - box.top
        x, y = (box.left + box.right) / 2, (box.top + box.bottom) / 2
        if not height or not any(
            panel.top <= y <= panel.bottom
            and height <= panel.left - box.right <= height * 8
            for panel in lines
        ):
            continue
        value = int(word.text)
        column = next(
            (group for group in columns if abs(group[0][0] - x) <= height * 0.55), None
        )
        entry = (x, y, value, index)
        if column is None:
            columns.append([entry])
        else:
            column.append(entry)
    counters = []
    for column in columns:
        steps = [b[2] - a[2] for a, b in zip(column, column[1:])]
        if (
            len(steps) >= 3
            and all(0 < step <= 30 for step in steps)
            and sum(step > 1 for step in steps) >= 3
        ):
            counters.extend(entry[3] for entry in column)
    return counters


def _phrase(words: list[OcrWord], hint: str, *, partial_word=False) -> str:
    rows = _rows(words)
    text = " ".join(word.text for row in rows for word in row)
    text = re.sub(r"\[\s*([^\]]*?)\s*\]", r"[\1]", text)
    text = re.sub(r"\s+([,.\-])", r"\1", text)

    if partial_word and "".join(text.split()) == "".join(hint.split()):
        # A word cut off by a printed answer line can span multiple PDF fragments.
        return hint
    return text


def _text_with_emphasis(text, items, box):
    ordered = [word for row in _rows(items) for word in row]
    spans = align_spans(text, ordered) if any(w.source_spans for w in ordered) else ()
    fallback = (OcrWord(text, False, box, source_spans=spans),)
    if not any(
        w.source_bold is not None or w.source_underline is not None for w in ordered
    ):
        return fallback
    source = [
        (char, word) for word in ordered for char in word.text if not char.isspace()
    ]
    if "".join(char for char, _ in source) != "".join(text.split()):
        return fallback
    offset = 0
    styled = []
    for token in re.finditer(r"\S+", text):
        marks = [word for _, word in source[offset : offset + len(token[0])]]
        offset += len(token[0])
        bold = {word.source_bold for word in marks}
        underline = {word.source_underline for word in marks}
        styled.append(
            OcrWord(
                token[0],
                False,
                box,
                source_bold=bold.pop() if len(bold) == 1 else None,
                source_underline=underline.pop() if len(underline) == 1 else None,
                source_spans=slice_spans(spans, *token.span()),
            )
        )
    return tuple(styled) if " ".join(w.text for w in styled) == text else fallback


def _rules(paths, width, height):
    found = []
    for box in paths:
        if not (
            0.03 * width <= box.right - box.left <= 0.32 * width
            and box.bottom - box.top <= 0.006 * height
        ):
            continue
        if any(
            abs(old.left - box.left) < width * 0.006
            and abs(old.right - box.right) < width * 0.006
            and abs(old.top - box.top) < height * 0.006
            for old in found
        ):
            continue
        found.append(box)
    return found


def fill_line(words, rules, hint):
    hints = [part.strip() for part in BLANK.split(hint)]
    if len(hints) != len(rules) + 1:
        hints = [""] * (len(rules) + 1)
    parts = []
    previous = -1
    for rule in sorted(rules, key=lambda r: r.left):
        segment = [
            w for w in words if previous <= (w.box.left + w.box.right) / 2 < rule.left
        ]
        parts.append(_phrase(segment, hints[len(parts)], partial_word=True))
        previous = rule.left
    tail = [w for w in words if (w.box.left + w.box.right) / 2 >= previous]
    return " ".join(chunk + " ________" for chunk in parts) + (
        " " + _phrase(tail, hints[-1], partial_word=True) if tail else ""
    )


def _expanded(box, paths, words, width, height):
    left, top, right, bottom = box.left, box.top, box.right, box.bottom
    for p in paths:
        if (
            _inside(p, box)
            and p.left >= box.left - width * 0.018
            and p.right <= box.right + width * 0.018
            and p.top >= box.top - height * 0.008
            and p.bottom <= box.bottom + height * 0.008
        ):
            left, top, right, bottom = (
                min(left, p.left),
                min(top, p.top),
                max(right, p.right),
                max(bottom, p.bottom),
            )
    dx, dy = round(width * 0.005), round(height * 0.003)
    top = max(0, top - dy)
    for word in words:
        p = word.box
        if (
            p.left < right
            and p.right > left
            and p.top < top + dy
            and top < p.bottom < top + height * 0.02
            and not _inside(p, box)
        ):
            top = p.bottom + 1
    return SourceBox(
        max(0, left - dx),
        min(box.top, top),
        min(width, right + dx),
        min(height, bottom + dy),
    )


def _bounds(blocks):
    boxes = [box for item in blocks if (box := _box(item))]
    if boxes:
        return SourceBox(
            min(b.left for b in boxes),
            min(b.top for b in boxes),
            max(b.right for b in boxes),
            max(b.bottom for b in boxes),
        )
    return None


def _prepare(blocks):
    prepared = []
    for block in blocks:
        text = _text(block)
        match = PROBLEM.match(text)
        if match and text[match.end() :].strip():
            prepared.append(
                replace(
                    block,
                    words=(OcrWord(match[0], False, _box(block)),),
                    role="section",
                )
            )
            text = text[match.end() :].strip()
            block = OcrParagraph((OcrWord(text, False, _box(block)),))
        if (
            prepared
            and INSTRUCTION.match(text)
            and re.fullmatch(r"\d{1,3}", _text(prepared[-1]))
        ):
            number = prepared[-1]
            first, second = _box(number), _box(block)
            if (
                first
                and second
                and first.left < second.left
                and first.bottom > second.top
                and first.top < second.bottom
            ):
                prepared.pop()
                block = replace(
                    block,
                    words=(
                        OcrWord(
                            _text(number) + " " + text, False, _bounds([number, block])
                        ),
                    ),
                )
        prepared.append(block)
    return prepared


def _ordered_groups(chunks):
    pending = []
    for group in chunks:
        if PROBLEM.match(_text(group[0])):
            pending.append(group)
        else:
            yield from sorted(
                pending, key=lambda part: int(PROBLEM.match(_text(part[0]))[1])
            )
            pending.clear()
            yield group
    yield from sorted(pending, key=lambda part: int(PROBLEM.match(_text(part[0]))[1]))


def group_exercises(page: OcrPage) -> OcrPage:
    blocks = _prepare(
        block
        for block in (page.paragraphs or ())
        if not (
            isinstance(block, OcrParagraph)
            and block.label == "PageFooter"
            and printed_footer_label(_text(block))
        )
    )
    chunks = []
    for i, block in enumerate(blocks):
        text = _text(block)
        last = blocks[i - 1] if i else None
        if isinstance(block, OcrParagraph) and block.label != "PageHeader":
            if PROBLEM.match(text):
                block = replace(block, role="section")
            elif (
                INSTRUCTION.match(text)
                or re.match(r"^\d+[.)]?\s+\D", text)
                and "?" in text
            ):
                block = replace(block, role="instruction")
        start = isinstance(block, OcrParagraph) and (
            block.role in ("section", "instruction", "title")
            or block.label in ("Caption", "PageHeader")
            or text.startswith("JE ")
        )
        # Split illustrated subquestions at their supporting picture.
        if (
            isinstance(block, SourceFigure)
            and last
            and BLANK.search(_text(last))
            and i + 1 < len(blocks)
            and BLANK.search(_text(blocks[i + 1]))
        ):
            start = True
        if (
            isinstance(block, OcrParagraph)
            and block.label == "PageHeader"
            and text.isdigit()
            and i + 1 < len(blocks)
        ):
            if any(
                isinstance(b, OcrParagraph)
                and b.label == "PageHeader"
                and _text(b).isupper()
                for b in blocks[i + 1 : i + 4]
            ):
                continue
        if not chunks or start:
            chunks.append([])
        chunks[-1].append(block)
    result = []
    exercises = []
    for group in _ordered_groups(chunks):
        start = len(result)
        result.extend(group)
        first = group[0]
        text = _text(first)
        problem = PROBLEM.match(text)
        numeric_question = (
            isinstance(first, OcrParagraph)
            and first.role == "instruction"
            and any(SHORT_QUESTION.search(_text(item)) for item in group)
            and not any(isinstance(item, OcrTable) for item in group)
        )
        has_answer = any(
            BLANK.search(_text(item))
            or isinstance(item, SourceFigure)
            and item.kind == "answer"
            or isinstance(item, OcrParagraph)
            and item.role == "answer"
            for item in group
        )
        if not has_answer and (
            numeric_question or problem and any("?" in _text(item) for item in group)
        ):
            result.append(
                OcrParagraph(
                    (OcrWord("________________", False),), "answer", "WritingLine"
                )
            )
        is_task = (
            problem
            or isinstance(first, OcrParagraph)
            and (first.role == "instruction" or first.label == "Caption")
            or isinstance(first, SourceFigure)
            and any(BLANK.search(_text(b)) for b in group)
        )
        if not is_task:
            continue
        box = _bounds(group)
        if box:
            number = problem or re.match(r"^(\d{1,4})\b", text)
            exercises.append(
                Exercise(start, len(result), box, int(number[1]) if number else None)
            )
    return replace(page, paragraphs=tuple(result), exercises=tuple(exercises))


def _matching_support(blocks, raster, width_points, alerts):
    # The gap and order between the two lists are part of the task.
    for index in reversed(range(len(blocks))):
        if not re.match(r"^(?:\d+[.)]?\s+)?relie\b", _text(blocks[index]), re.I):
            continue
        end = index + 1
        while end < len(blocks):
            block = blocks[end]
            if (
                INSTRUCTION.match(_text(block))
                or isinstance(block, OcrParagraph)
                and (
                    block.label in ("PageFooter", "PageHeader")
                    or block.role in ("section", "title")
                )
            ):
                break
            end += 1
        content = blocks[index + 1 : end]
        box = _bounds(content)
        if box and len(content) >= 3 and box.right - box.left > raster.width * 0.4:
            bounds = SourceBox(
                max(0, box.left - 10),
                max(0, box.top - 10),
                min(raster.width, box.right + 10),
                min(raster.height, box.bottom + 10),
            )
            blocks[index + 1 : end] = [_figure(raster, bounds, width_points, "figure")]
            alerts.append(
                "Exercice à relier conservé en image. Vérifier la lisibilité et les points de liaison."
            )


def fuse_native(
    base: OcrPage,
    layout: OcrPage,
    native: NativeLayer,
    image: bytes,
    width_points: float,
) -> OcrPage:
    zones = list(layout.paragraphs or ())
    if not zones:
        return replace(base, needs_layout_review=True)
    words = [w for row in native.lines for w in row if w.box]
    remaining = set(range(len(words)))
    selected = [[] for _ in zones]
    alerts = list(layout.alerts)
    source_labels = set()
    with Image.open(BytesIO(image)) as raster:
        width, height = raster.size
        # A token belongs to one region. Prefer the tighter region on overlaps.
        boxes = [_box(block) for block in zones]
        for j, word in enumerate(words):
            candidates = [i for i, b in enumerate(boxes) if b and _inside(word.box, b)]
            if not candidates and len(word.text) <= 3:
                # A unit or punctuation mark can protrude past an OCR box.
                candidates = [
                    i
                    for i, b in enumerate(boxes)
                    if b
                    and isinstance(zones[i], OcrParagraph)
                    and b.top * 2 <= word.box.top + word.box.bottom <= b.bottom * 2
                    and b.left - width * 0.012
                    <= (word.box.left + word.box.right) / 2
                    <= b.right + width * 0.012
                ]
            if candidates:
                index = min(
                    candidates,
                    key=lambda i: (
                        (boxes[i].right - boxes[i].left)
                        * (boxes[i].bottom - boxes[i].top)
                    ),
                )
                selected[index].append(word)
                remaining.remove(j)
        remaining.difference_update(_fluence_counters(zones, boxes, words, remaining))
        result = []
        raster_blocks = []
        rules = _rules(native.paths, width, height)
        for block, box, items in zip(zones, boxes, selected, strict=True):
            if not box:
                result.append(block)
                continue
            if isinstance(block, SourceFigure):
                bounds = _expanded(box, native.paths, words, width, height)
                if (
                    block.kind == "formula"
                    and items
                    and any("=" in w.text for w in items)
                ):
                    items.extend(
                        OcrWord("________", False, r) for r in rules if _inside(r, box)
                    )
                    result.append(
                        OcrParagraph(
                            (OcrWord(_phrase(items, ""), False, box),), "answer"
                        )
                    )
                else:
                    result.append(_figure(raster, bounds, width_points, block.kind))
                continue
            if not isinstance(block, OcrParagraph):
                result.append(block)
                continue
            hint = _text(block)
            if block.label == "PageFooter" and (label := printed_footer_label(hint)):
                native_label = (
                    printed_footer_label(items[0].text) if len(items) == 1 else None
                )
                source_labels.add(native_label or label)
                continue
            if not items:
                raster_blocks.append(len(result))
                result.append(block)
                alerts.append("Texte lu sur l’image à vérifier.")
                continue
            if any(_inside(area, box) for area in native.raster_regions):
                raster_blocks.append(len(result))
                result.append(block)
                alerts.append("Caractères non extractibles dans un bloc.")
                continue
            blanks = [
                r
                for r in rules
                if _inside(r, box)
                and not any(
                    w.source_underline
                    and w.box.left < r.right
                    and r.left < w.box.right
                    and abs(w.box.bottom - r.bottom) <= (w.box.bottom - w.box.top) * 0.6
                    for w in items
                )
                and any(
                    w.box.left < r.left
                    and abs(w.box.bottom - r.bottom) < height * 0.019
                    for w in items
                )
            ]
            if (
                INSTRUCTION.match(hint)
                or len(blanks) == 1
                and not BLANK.search(hint)
                and not re.search(r"[:=]", hint)
            ):
                blanks = []
            if (
                len(blanks) > 1
                and block.label == "Text"
                and max(r.top for r in blanks) - min(r.top for r in blanks)
                < height * 0.01
            ):
                text = fill_line(items, blanks, hint)
                if len(BLANK.sub("", hint).split()) > len(
                    text.replace("________", "").split()
                ):
                    alerts.append("Syllabe ou début de mot à vérifier.")
                    result.append(_figure(raster, box, width_points, "answer"))
                else:
                    result.append(
                        OcrParagraph(
                            _text_with_emphasis(text, items, box), "answer", block.label
                        )
                    )
                continue
            if (
                blanks
                and block.label == "Text"
                and not any(BLANK.search(w.text) for w in items)
            ):
                for rule in blanks:
                    # The ink of a rule lies below the letters. Use the closest
                    # text baseline when ordering it with its neighbours.
                    line = min(items, key=lambda w: abs(w.box.bottom - rule.bottom)).box
                    marker = SourceBox(rule.left, line.top, rule.right, line.bottom)
                    items.append(OcrWord("________", False, marker))
            text = _phrase(items, "")
            if blanks and len(BLANK.findall(hint)) == len(BLANK.findall(text)):
                # The visual reader can describe a printed line with dots.
                # Compare the surrounding letters against the actual placeholders.
                markers = iter(BLANK.findall(text))
                hint = BLANK.sub(lambda _: next(markers), hint)
            text, spacing_hint = reconcile_spaces(
                text, hint, _rows(items), native.glyph_bounds
            )
            if block.label == "Checkbox":
                text = hint[0] + " " + text
                spacing_hint = None
            if re.findall(r"\d+", text) != re.findall(r"\d+", hint):
                alerts.append("Nombres à vérifier entre le PDF et la lecture visuelle.")
            role = block.role
            if role == "title" and (PROBLEM.match(text) or INSTRUCTION.match(text)):
                role = "section"
            if text.startswith("JE "):
                role = "section"
            if (
                role == "title"
                and base.printed_number
                and base.paragraphs
                and _text(base.paragraphs[0]) == text
            ):
                layout = replace(layout, printed_number=base.printed_number)
            styled = _text_with_emphasis(text, items, box)
            if any(w.source_spans for w in items) and not any(
                w.source_spans for w in styled
            ):
                alerts.append(REVIEW_SOURCE_INK)
            result.append(OcrParagraph(styled, role, block.label, spacing_hint))

        if raster_blocks:
            sampled = read_raster_styles(
                OcrPage(
                    base.number, (), paragraphs=tuple(result[i] for i in raster_blocks)
                ),
                image,
            )
            alerts.extend(sampled.alerts)
            layout = replace(layout, raster_text=sampled.raster_text)
            for index, block in zip(raster_blocks, sampled.paragraphs, strict=True):
                result[index] = block

        # Keep geometric workspaces missed by the visual model.
        for figure in base.figures:
            if any(
                isinstance(b, SourceFigure)
                and _inside(b.box, figure.box)
                and b.box.bottom - b.box.top
                > 0.38 * (figure.box.bottom - figure.box.top)
                for b in result
            ):
                continue
            if any(
                isinstance(b, SourceFigure)
                and b.box.overlaps(figure.box)
                and b.box.right - b.box.left
                > 0.45 * (figure.box.right - figure.box.left)
                for b in result
            ):
                continue
            if any(
                isinstance(b, OcrParagraph)
                and _box(b)
                and _inside(_box(b), figure.box)
                and len(_text(b)) > 8
                for b in result
            ):
                continue
            if any(
                w.box and figure.box.contains(w.box) and len(w.text) > 8 for w in words
            ):
                continue
            offset = next(
                (
                    i
                    for i, b in enumerate(result)
                    if _box(b) and _box(b).top > figure.box.top
                ),
                len(result),
            )
            result.insert(offset, figure)
        if any(words[i].box in native.symbols for i in remaining):
            alerts.append(
                "Pictogramme hors des zones reconnues. Vérifier sa présence et sa position."
            )
        left = [
            words[i]
            for i in remaining
            if words[i].box not in native.symbols
            and not any(
                isinstance(b, SourceFigure) and _inside(words[i].box, b.box)
                for b in result
            )
        ]
        for row in _rows(left):
            if (
                len(row) == 1
                and row[0].text == layout.printed_number
                and row[0].box.top < height * 0.16
            ):
                continue
            alerts.append("Éléments hors des blocs détectés. Vérifier leur position.")
            offset = next(
                (
                    i
                    for i, b in enumerate(result)
                    if _box(b) and _box(b).top > row[0].box.top
                ),
                len(result),
            )
            result.insert(offset, OcrParagraph(tuple(row)))
        _matching_support(result, raster, width_points, alerts)
        preserve_framed_supports(result, raster, native, width_points, alerts)
        preserve_writing_grids(result, raster, native, width_points, alerts)
    title = next(
        (b for b in result if isinstance(b, OcrParagraph) and b.role == "title"), None
    )
    if not title and layout.printed_number:
        header = next(
            (
                i
                for i, b in enumerate(result)
                if isinstance(b, OcrParagraph)
                and b.label == "PageHeader"
                and _text(b).isupper()
                and len(_text(b)) > 3
            ),
            None,
        )
        if header is not None:
            title = replace(result[header], role="title")
            result[header] = title
    if title and layout.printed_number:
        result.insert(0, result.pop(result.index(title)))
    return group_exercises(
        replace(
            layout,
            paragraphs=tuple(result),
            lines=tuple(p.words for p in result if isinstance(p, OcrParagraph)),
            figures=tuple(p for p in result if isinstance(p, SourceFigure)),
            alerts=tuple(dict.fromkeys(alerts)),
            needs_layout_review=layout.needs_layout_review or bool(alerts),
            source_label=next(iter(source_labels)) if len(source_labels) == 1 else None,
        )
    )
