"""Keep recognized exercises and their subquestions together in Word."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from docx.document import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.text.paragraph import Paragraph
from lxml.etree import _Element
from pypdf import PdfReader

from src.adapters.exercises.structure import BLANK
from src.adapters.word.word_layout import exercise_starts
from src.adapters.word.word_pagination import (
    bookmark_ids,
    edge_paragraphs,
    mark_boundary,
)
from src.domain.ocr import (
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceFigure,
    WorkHint,
)

NAME = re.compile(r"PepEx(\d+)P(\d+)N(\d+)Q(\d+)([BE])")
QUESTION = re.compile(r"^\s*(?:\(([a-z]|\d{1,2})\)|([a-z]|\d{1,2})[.)])\s+", re.I)
PLANNED_BREAK = re.compile(r"PepCap(\d+)([PT])")


@dataclass(frozen=True)
class ExerciseGroup:
    start: int
    end: int
    label: int
    continuations: tuple[int, ...] = ()
    heading_start: int | None = None
    work: WorkHint | None = None

    @property
    def begin(self) -> int:
        return self.start if self.heading_start is None else self.heading_start


@dataclass(frozen=True)
class ExerciseLayout:
    source: int
    blocks: tuple[OcrParagraph | OcrTable | SourceFigure, ...]
    elements: list[_Element]
    groups: tuple[ExerciseGroup, ...]


@dataclass(frozen=True)
class ExerciseMarks:
    source: int
    label: int
    segments: tuple[tuple[str, str], ...]

    @property
    def beginning(self) -> str:
        return self.segments[0][0]


def _has_blank(block) -> bool:
    return isinstance(block, OcrParagraph) and any(
        BLANK.search(w.text) for w in block.words
    )


def _is_heading(block) -> bool:
    if not isinstance(block, OcrParagraph):
        return False
    if block.role in ("title", "section"):
        return True
    text = " ".join(w.text for w in block.words)
    return block.label == "PageHeader" and text.isupper() and len(text.split()) <= 8


def exercise_groups(page: OcrPage) -> tuple[ExerciseGroup, ...]:
    """Attach preceding headings and illustrated continuations to each exercise."""
    blocks = page.paragraphs or ()
    groups = []
    for ordinal, exercise in enumerate(page.exercises, 1):
        start, end = exercise.start, exercise.end
        if not 0 <= start < end <= len(blocks):
            continue
        if (
            groups
            and groups[-1].end == start
            and exercise.number is None
            and isinstance(blocks[start], SourceFigure)
            and _has_blank(blocks[start - 1])
            and start + 1 < end
            and _has_blank(blocks[start + 1])
        ):
            previous = groups[-1]
            groups[-1] = replace(
                previous, end=end, continuations=(*previous.continuations, start)
            )
        else:
            heading = start
            previous_end = groups[-1].end if groups else 0
            while heading > previous_end and _is_heading(blocks[heading - 1]):
                heading -= 1
            groups.append(
                ExerciseGroup(
                    start,
                    end,
                    exercise.number or ordinal,
                    heading_start=heading,
                    work=exercise.work,
                )
            )
    return tuple(groups) or _text_groups(
        tuple(
            " ".join(w.text for w in block.words)
            if isinstance(block, OcrParagraph)
            else ""
            for block in blocks
        )
    )


def _text_groups(texts: tuple[str, ...]) -> tuple[ExerciseGroup, ...]:
    starts = exercise_starts(texts)
    groups = []
    for ordinal, (start, end) in enumerate(zip(starts, (*starts[1:], len(texts))), 1):
        number = re.search(r"\d{1,4}", texts[start])
        groups.append(ExerciseGroup(start, end, int(number[0]) if number else ordinal))
    return tuple(groups)


def text_layout(source: int, paragraphs: list[Paragraph]) -> ExerciseLayout | None:
    texts = tuple(paragraph.text for paragraph in paragraphs)
    groups = _text_groups(texts)
    if not groups:
        return None
    return ExerciseLayout(
        source,
        tuple(OcrParagraph((OcrWord(text, False),)) for text in texts),
        [paragraph._p for paragraph in paragraphs],
        groups,
    )


def _cuts(blocks) -> list[int]:
    # A sequence starting at a or 1 is stronger evidence than a lone label.
    for scheme in ("abcdefghijklmnopqrstuvwxyz", tuple(map(str, range(1, 100)))):
        starts = []
        for i, block in enumerate(blocks):
            if not isinstance(block, OcrParagraph) or block.role in (
                "caption",
                "answer",
            ):
                continue
            match = QUESTION.match(" ".join(word.text for word in block.words))
            if match and len(starts) < len(scheme):
                label = (match[1] or match[2]).lower()
                if label == scheme[len(starts)]:
                    starts.append(i)
        if len(starts) >= 2:
            return starts[1:]
    return []


def _keep(document: Document, elements, *, with_next: bool) -> None:
    for element in elements:
        Paragraph(element, document).paragraph_format.keep_with_next = with_next


def mark_exercises(document: Document, layouts, replacements) -> None:
    ids = bookmark_ids(document)
    for layout in layouts:
        for ordinal, exercise in enumerate(layout.groups, 1):
            blocks = layout.blocks[exercise.start : exercise.end]
            elements = layout.elements[exercise.begin : exercise.end]
            cuts = {
                *(index + exercise.start - exercise.begin for index in _cuts(blocks)),
                *(index - exercise.begin for index in exercise.continuations),
            }
            boundaries = [0, *sorted(cuts), len(elements)]
            name = f"PepEx{layout.source}P{ordinal}N{exercise.label}Q"
            for index, (first, last) in enumerate(zip(boundaries, boundaries[1:]), 1):
                segment = [
                    part
                    for element in elements[first:last]
                    for part in replacements.get(element, (element,))
                ]
                for element in segment:
                    if element.tag == qn("w:tbl"):
                        _keep(
                            document, element.xpath("./w:tr/w:tc/w:p"), with_next=True
                        )
                    else:
                        formatting = Paragraph(element, document).paragraph_format
                        formatting.keep_together = True
                        formatting.keep_with_next = True
                first_p = edge_paragraphs(segment[0], end=False)[0]
                last_row = edge_paragraphs(segment[-1], end=True)
                mark_boundary(first_p, f"{name}{index}B", next(ids), end=False)
                mark_boundary(last_row[-1], f"{name}{index}E", next(ids), end=True)
                if last == len(elements):
                    _keep(document, last_row, with_next=False)


def read_marks(document: Document) -> tuple[ExerciseMarks, ...]:
    exercises = defaultdict(list)
    for name in document.element.body.xpath(".//w:bookmarkStart/@w:name"):
        match = NAME.fullmatch(name)
        if match and match[5] == "B":
            exercises[int(match[1]), int(match[2]), int(match[3])].append(
                (name, name[:-1] + "E")
            )
    return tuple(
        ExerciseMarks(source, label, tuple(segments))
        for (source, _, label), segments in exercises.items()
    )


def rendered_units(path: Path, *, double_a5: bool) -> dict[str, tuple[int, bool]]:
    with PdfReader(path) as reader:
        units = {}
        for name, mark in reader.named_destinations.items():
            key = name.lstrip("/")
            if not NAME.fullmatch(key):
                continue
            page_number = reader.get_destination_page_number(mark)
            if not 0 <= page_number < len(reader.pages):
                continue
            page = reader.pages[page_number].mediabox
            if double_a5 and mark.left is None:
                continue
            right = double_a5 and mark.left >= (page.left + page.right) / 2
            units[key] = (page_number, right)
        return units


def allow_question_breaks(
    document: Document, exercises: tuple[ExerciseMarks, ...]
) -> None:
    cuts = {end for exercise in exercises for _, end in exercise.segments[:-1]}
    for bookmark in document.element.body.xpath(".//w:bookmarkStart"):
        if bookmark.get(qn("w:name")) not in cuts:
            continue
        paragraph = bookmark.getparent()
        row = next(paragraph.iterancestors(qn("w:tr")), None)
        _keep(
            document,
            row.xpath("./w:tc/w:p") if row is not None else (paragraph,),
            with_next=False,
        )


def mark_native_exercise_starts(document: Document) -> None:
    if read_marks(document):
        return
    paragraphs = document.paragraphs
    layout = text_layout(0, paragraphs)
    if layout is None:
        return
    ids = bookmark_ids(document)
    for ordinal, group in enumerate(layout.groups, 1):
        opening = paragraphs[group.start]._p
        name = f"PepEx0P{ordinal}N{group.label}Q1"
        mark_boundary(opening, name + "B", next(ids), end=False)
        mark_boundary(opening, name + "E", next(ids), end=True)


def mark_planned_breaks(document: Document, planned) -> None:
    ids = bookmark_ids(document)
    for paragraph, table_spacer in planned:
        identifier = next(ids)
        name = f"PepCap{identifier}{'T' if table_spacer else 'P'}"
        mark_boundary(paragraph._p, name, identifier, end=False)


def clear_planned_breaks(document: Document) -> bool:
    changed = False
    for start in document.element.body.xpath(".//w:bookmarkStart"):
        match = PLANNED_BREAK.fullmatch(start.get(qn("w:name"), ""))
        if not match:
            continue
        paragraph = start.getparent()
        if match[2] == "T":
            paragraph.getparent().remove(paragraph)
        else:
            end = start.getnext()
            if (
                end is not None
                and end.tag == qn("w:bookmarkEnd")
                and end.get(qn("w:id")) == start.get(qn("w:id"))
            ):
                paragraph.remove(end)
            paragraph.remove(start)
            Paragraph(paragraph, document).paragraph_format.page_break_before = None
        changed = True
    return changed


def excess_exercises(exercises, units, maximum):
    by_sheet = defaultdict(list)
    for exercise in exercises:
        if unit := units.get(exercise.beginning):
            by_sheet[unit[0]].append(exercise)
    return tuple(group[maximum] for group in by_sheet.values() if len(group) > maximum)


def move_exercises_to_next_sheet(document: Document, exercises) -> None:
    starts = {exercise.beginning for exercise in exercises}
    for mark in document.element.body.xpath(".//w:bookmarkStart"):
        if mark.get(qn("w:name")) not in starts:
            continue
        paragraph = mark.getparent()
        table = next(paragraph.iterancestors(qn("w:tbl")), None)
        if table is not None:
            paragraph = OxmlElement("w:p")
            table.addprevious(paragraph)
            format = Paragraph(paragraph, document).paragraph_format
            format.line_spacing = Pt(1)
            format.space_after = Pt(0)
            format.keep_with_next = True
        Paragraph(paragraph, document).paragraph_format.page_break_before = True
