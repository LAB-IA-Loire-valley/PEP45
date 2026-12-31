"""Reserve physical room for answers and leave measurable markers for PDF review."""

import re
from copy import deepcopy
from math import ceil

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from src.adapters.reading.fonts import measurement_font
from src.adapters.word.word_pagination import bookmark_ids, mark_boundary
from src.domain.ocr import OcrParagraph, SourceFigure

TRACE = re.compile(
    r"\b(?:trace(?:r|z)?|construi(?:s|re|sez)|dessine(?:r|z)?|reproduis|reproduire)\b",
    re.I,
)
MEASURE = re.compile(
    r"\b(rayon|diamètre)\s+(?:de\s+)?(\d+(?:[.,]\d+)?)\s*(cm|mm)\b", re.I
)
SHORT = re.compile(
    r"(?P<blank>_{2,}|\.{3,}|…)(?:(?P<gap>[ \u00a0\u202f]*)(?P<unit>km|cm|mm|dm|m[²³]?|kg|mg|g|mL|cL|dL|L|h|min|s|€|%|°C)(?!\w))?",
    re.I,
)
WORK_MARK = re.compile(r"PepWork(\d+)N(\d+)I(\d+)([ATG])(\d+)B")


def _marker(run, name, ids, *, before):
    identifier = next(ids)
    marker = OxmlElement("w:bookmarkStart")
    marker.set(qn("w:id"), str(identifier))
    marker.set(qn("w:name"), name)
    stop = OxmlElement("w:bookmarkEnd")
    stop.set(qn("w:id"), str(identifier))
    (run._r.addprevious if before else run._r.addnext)(marker)
    marker.addnext(stop)


def _reserve_blank(paragraph, match, settings, name, ids):
    """Split only the affected runs, retaining font, emphasis and source colors."""
    start, stop = match.span("blank")
    unit_end = match.end()
    runs = list(paragraph.runs)
    offset = 0
    blank_runs = []
    last = None
    for original in runs:
        text = original.text
        end = offset + len(text)
        if end <= start or offset >= unit_end:
            offset = end
            continue
        limits = [
            offset,
            *(i for i in (start, stop, unit_end) if offset < i < end),
            end,
        ]
        for left, right in zip(limits, limits[1:]):
            element = deepcopy(original._r)
            original._r.addprevious(element)
            part = Run(element, paragraph)
            value = text[left - offset : right - offset]
            if stop <= left < unit_end:
                value = value.replace(" ", "\u00a0")
            part.text = value
            if start <= left < stop:
                blank_runs.append(part)
            if right == unit_end:
                last = part
        original._r.getparent().remove(original._r)
        offset = end

    if not blank_runs or last is None:
        return
    blank = match["blank"]
    font = measurement_font(settings.font, settings.font_size, settings.bold, False)
    natural = font.getlength(blank) / 4
    minimum = max(Mm(25).pt, settings.font_size * 3.5)
    if 0 < natural < minimum:
        for part in blank_runs:
            properties = part._r.get_or_add_rPr()
            scale = properties.find(qn("w:w"))
            if scale is None:
                scale = OxmlElement("w:w")
                properties.insert_element_before(
                    scale,
                    "w:spacing",
                    "w:sz",
                    "w:highlight",
                    "w:u",
                    "w:color",
                    "w:rPrChange",
                )
            scale.set(qn("w:val"), str(min(600, ceil(100 * minimum / natural))))
    mark = f"{name}A{round(minimum * 20)}"
    _marker(blank_runs[0], mark + "B", ids, before=True)
    _marker(blank_runs[-1], mark + "E", ids, before=False)
    if match["unit"]:
        _marker(last, mark + "U", ids, before=False)


def _trace_room(text):
    measure = MEASURE.search(text)
    if not measure or not TRACE.search(text):
        return None
    amount = float(measure[2].replace(",", "."))
    radius = amount * (10 if measure[3].lower() == "cm" else 1)
    if measure[1].lower() == "diamètre":
        radius /= 2
    return radius + 5


def reserve_workspaces(document, layouts, settings, on_review):
    ids = bookmark_ids(document)
    for layout in layouts:
        for group in layout.groups:
            instruction = ""
            trace_pending = False
            marked = set()
            for index in range(group.start, group.end):
                block = layout.blocks[index]
                if (
                    getattr(block, "writing_grids", ())
                    and layout.elements[index] not in marked
                ):
                    paragraph = Paragraph(layout.elements[index], document)
                    marked.add(paragraph._p)
                    for run in paragraph.runs:
                        drawing = run._r.xpath(
                            "./w:drawing/wp:inline[wp:docPr/@descr='Grille d’écriture']/wp:extent"
                        )
                        if drawing:
                            width = round(int(drawing[0].get("cx")) / 635)
                            name = f"PepWork{layout.source}N{group.label}I{next(ids)}G{width}B"
                            _marker(run, name, ids, before=True)
                if isinstance(block, OcrParagraph):
                    paragraph = Paragraph(layout.elements[index], document)
                    if block.role == "instruction" or index == group.start:
                        instruction = paragraph.text
                        trace_pending = _trace_room(instruction) is not None
                    for match in reversed(list(SHORT.finditer(paragraph.text))):
                        if not match["unit"] and not (
                            block.role == "answer"
                            or group.work
                            and group.work.kind == "short"
                            and group.work.block == index
                            or "=" in paragraph.text
                        ):
                            continue
                        name = f"PepWork{layout.source}N{group.label}I{next(ids)}"
                        _reserve_blank(paragraph, match, settings, name, ids)
                elif isinstance(block, SourceFigure) and trace_pending:
                    if (
                        group.work
                        and group.work.kind == "trace"
                        and group.work.block != index
                    ):
                        continue
                    if block.kind != "figure" or block.width_points > 70:
                        continue
                    trace_pending = False
                    margin = _trace_room(instruction)
                    if margin > 200:
                        if on_review:
                            on_review(
                                layout.source,
                                f"Exercice {group.label} · le tracé dépasse le format choisi.",
                            )
                        continue
                    paragraph = Paragraph(layout.elements[index], document)
                    paragraph.paragraph_format.space_before = Mm(margin)
                    paragraph.paragraph_format.space_after = Mm(margin)
                    name = f"PepWork{layout.source}N{group.label}I{next(ids)}T{Mm(margin).twips}B"
                    mark_boundary(paragraph._p, name, next(ids), end=False)
            if trace_pending and on_review:
                on_review(
                    layout.source,
                    f"Exercice {group.label} · vérifier le repère du tracé.",
                )
