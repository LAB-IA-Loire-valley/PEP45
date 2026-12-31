"""Check the pagination of editable table text in the rendered PDF."""

import re
import unicodedata
from bisect import bisect_right
from collections import defaultdict
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from itertools import count
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.hyperlink import Hyperlink
from docx.text.run import Run
from pypdf import PdfReader
from pypdfium2 import PdfDocument

from src.adapters.word.word_tables import TABLE_WORD

POSITION_TOLERANCE = 1.5  # points for Writer and PDFium rounding


@dataclass(frozen=True)
class RenderedWord:
    start: str
    end: str
    text: str
    size: float
    table: int
    header: bool
    depth: float | None = None


def document_for_table_review(
    source: Path | BytesIO,
) -> tuple[bytes | None, tuple[RenderedWord, ...], bool]:
    """Mark word boundaries in a temporary Word used to render the PDF."""
    document = Document(source)
    bookmark_ids = document.element.xpath(".//w:bookmarkStart/@w:id")
    identifiers = count(
        max((int(v) for v in bookmark_ids if v.isdecimal()), default=-1) + 1
    )
    words = []
    incomplete = False
    for table_index, table in enumerate(document.tables, 1):
        seen = set()
        for row in table.rows:
            header = row._tr.xpath(
                "./w:trPr/w:tblHeader[not(@w:val='0' or @w:val='false' or @w:val='off')]"
            )
            for cell in row.cells:
                if cell._tc in seen:
                    continue
                seen.add(cell._tc)
                for paragraph in cell.paragraphs:
                    if not paragraph.text.strip():
                        continue
                    marked = _mark_paragraph(
                        paragraph, identifiers, table_index, bool(header)
                    )
                    if marked:
                        words.extend(marked)
                    else:
                        incomplete = True
    if not words:
        return None, (), incomplete
    output = BytesIO()
    document.save(output)
    return output.getvalue(), tuple(words), incomplete


def _mark_paragraph(paragraph, identifiers, table: int, header: bool):
    runs = [
        run
        for item in paragraph.iter_inner_content()
        for run in (item.runs if isinstance(item, Hyperlink) else (item,))
        if run.text
    ]
    text = "".join(run.text for run in runs)
    if text != paragraph.text or any(
        run._r.xpath(
            "./w:drawing | ./w:pict | ./w:fldChar | ./w:instrText | ./w:br[@w:type]"
        )
        for run in runs
    ):
        return []
    size = max(
        (run.font.size.pt for run in runs if run.font.size is not None),
        default=18,
    )
    spacing = paragraph.paragraph_format.line_spacing
    if isinstance(spacing, float):
        depth = max(size * 1.25, size * (spacing + 0.15))
    else:
        depth = max(size * 1.25, getattr(spacing, "pt", 0) + size * 0.15)
    starts, ends, words = {}, {}, []
    for token in TABLE_WORD.finditer(text):
        start, end = next(identifiers), next(identifiers)
        start_name, end_name = f"PEPTableWord{start}", f"PEPTableWord{end}"
        starts[token.start()] = (start_name, start)
        ends[token.end()] = (end_name, end)
        words.append(
            RenderedWord(start_name, end_name, token[0], size, table, header, depth)
        )
    boundaries = sorted(starts.keys() | ends.keys())
    offset = 0
    for run in runs:
        content = run.text
        stop = offset + len(content)
        cuts = [
            offset,
            *boundaries[
                bisect_right(boundaries, offset) : bisect_right(boundaries, stop - 1)
            ],
            stop,
        ]
        for first, last in zip(cuts[:-1], cuts[1:], strict=True):
            element = deepcopy(run._r)
            if last == stop:
                run._r.getparent().replace(run._r, element)
            else:
                run._r.addprevious(element)
            Run(element, run._parent).text = content[first - offset : last - offset]
            if first in starts:
                _bookmark(element, *starts[first], before=True)
            if last in ends:
                _bookmark(element, *ends[last], before=False)
        offset = stop
    return words


def _bookmark(run, name: str, identifier: int, *, before: bool) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(identifier))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(identifier))
    if (
        not before
        and run.getparent().tag == qn("w:hyperlink")
        and run.getnext() is None
    ):
        # Writer omits empty end bookmarks at the end of hyperlinks.
        tail = Run(run, None)
        text = tail.text
        offset = len(text) - 1
        while offset > 0 and unicodedata.combining(text[offset]):
            offset -= 1
        if offset:
            anchor = deepcopy(run)
            run.addnext(anchor)
            tail.text = text[:offset]
            Run(anchor, None).text = text[offset:]
            run = anchor
        run.addprevious(start)
        run.addnext(end)
        return
    if before:
        run.addprevious(start)
    else:
        run.addnext(start)
    start.addnext(end)


def check_table_render(
    path: Path, words: tuple[RenderedWord, ...]
) -> dict[int, list[str]]:
    alerts = defaultdict(list)
    table_headers = defaultdict(list)
    table_pages = defaultdict(set)
    with PdfReader(path) as reader:
        marks = {
            name.lstrip("/"): (page + 1, mark.left, mark.top)
            for name, mark in reader.named_destinations.items()
            if name.lstrip("/").startswith("PEPTableWord")
            and mark.left is not None
            and mark.top is not None
            and (page := reader.get_destination_page_number(mark)) >= 0
        }
        with PdfDocument(path) as pdf, ExitStack() as stack:
            pages = {}

            def text_page(number):
                if number not in pages:
                    page = pdf[number - 1]
                    stack.callback(page.close)
                    text = page.get_textpage()
                    stack.callback(text.close)
                    pages[number] = (page.get_width(), text)
                return pages[number]

            for word in words:
                start, end = marks.get(word.start), marks.get(word.end)
                if not start or not end:
                    alerts[0] = [
                        "Contrôle des tableaux indisponible pour certains mots. "
                        "Signets de position manquants dans le PDF."
                    ]
                    continue
                number = start[0]
                if word.header:
                    if word.text not in table_headers[word.table]:
                        table_headers[word.table].append(word.text)
                else:
                    table_pages[word.table].add(number)
                message = _word_issue(word, start, end, text_page)
                if message and message not in alerts[number]:
                    alerts[number].append(message)
            for table, occurrences in table_pages.items():
                if not table_headers[table] or len(occurrences) < 2:
                    continue
                for number in range(min(occurrences) + 1, max(occurrences) + 1):
                    _, text = text_page(number)
                    visible = _normalize(text.get_text_bounded())
                    missing = [
                        part
                        for part in table_headers[table]
                        if not re.search(
                            rf"(?<!\w){re.escape(_normalize(part))}(?!\w)", visible
                        )
                    ]
                    if missing:
                        titles = " », « ".join(missing)
                        alerts[number].append(
                            f"Tableau {table} · en-tête à vérifier (« {titles} »)."
                        )
    return dict(alerts)


def _normalize(text: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", text).replace("\u00ad", "").casefold().split()
    )


def _word_issue(word, start, end, text_page) -> str | None:
    page, left, top = start
    end_page, right, bottom = end
    if page != end_page or abs(top - bottom) > max(2, word.size * 0.45):
        return f"Tableau {word.table} · « {word.text} » coupé dans le PDF."
    width, text = text_page(page)
    if min(left, right) >= -0.5 and max(left, right) <= width + 0.5:
        visible = text.get_text_bounded(
            min(left, right) - POSITION_TOLERANCE,
            min(top, bottom) - (word.depth or word.size * 1.25),
            max(left, right) + POSITION_TOLERANCE,
            max(top, bottom) + POSITION_TOLERANCE,
        )
        if _normalize(word.text) in _normalize(visible):
            return None
    return f"Tableau {word.table} · texte incomplet ou illisible à vérifier (« {word.text} »)."
