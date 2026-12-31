"""Verify the pupil's working area in the actual PDF, including double-A5 columns."""

from contextlib import closing
from dataclasses import dataclass

from pypdf import PdfReader
from pypdfium2 import PdfDocument
from pypdfium2 import raw as pdfium

from src.adapters.word.word_layout import content_width
from src.adapters.word.workspaces import WORK_MARK

TOLERANCE = 1.5  # points, to account for rounding by Writer and PDFium


@dataclass(frozen=True)
class WorkIssue:
    source: int
    label: int
    message: str
    move: bool = False


def _bounds(page, section, x, double_a5):
    left = section.left_margin.pt
    width = content_width(section).pt
    if double_a5 and x >= page.get_width() / 2:
        left = page.get_width() - section.right_margin.pt - width
    return (
        left,
        section.bottom_margin.pt,
        left + width,
        page.get_height() - section.top_margin.pt,
    )


def _blank_issue(start, end, unit, column, minimum):
    if end[0] != start[0] or abs(end[2] - start[2]) > TOLERANCE:
        return "le blanc de réponse est coupé."
    if unit and (unit[0] != start[0] or abs(unit[2] - start[2]) > TOLERANCE):
        return "le blanc et son unité sont sur deux lignes différentes."
    if end[1] - start[1] < minimum - TOLERANCE:
        return "le blanc de réponse est trop court."
    if start[1] < column[0] - TOLERANCE or (unit or end)[1] > column[2] + TOLERANCE:
        return "la réponse dépasse la largeur de la colonne."
    return None


def _trace_issue(page, start, column, margin):
    images = [
        item.get_bounds()
        for item in page.get_objects(filter=[pdfium.FPDF_PAGEOBJ_IMAGE])
    ]
    # Writer includes its inline picture padding (9 pt) in the bookmark position.
    candidates = [
        box
        for box in images
        if abs(box[0] - start[1]) <= 9 + TOLERANCE
        and box[1] - TOLERANCE <= start[2] <= box[3] + TOLERANCE
    ]
    if len(candidates) != 1:
        return "vérifier la position du repère de tracé.", False
    marker = candidates[0]
    left, bottom, right, top = marker
    # Allow for a centre printed off-centre in its crop, as on Florence p. 124.
    zone = (left - margin, bottom - margin, right + margin, top + margin)
    if zone[0] < column[0] - TOLERANCE or zone[2] > column[2] + TOLERANCE:
        return "largeur insuffisante pour le tracé. Vérifier le format de page.", False
    if zone[1] < column[1] - TOLERANCE or zone[3] > column[3] + TOLERANCE:
        return "hauteur insuffisante pour le tracé. Vérifier le format de page.", True
    for other in images:
        if (
            other != marker
            and other[0] < zone[2] - TOLERANCE
            and other[2] > zone[0] + TOLERANCE
            and other[1] < zone[3] - TOLERANCE
            and other[3] > zone[1] + TOLERANCE
        ):
            return "une illustration empiète sur le tracé.", True
    text = page.get_textpage()
    try:
        # Use the actual ink bounds, not the height of the line box.
        for index in range(text.count_chars()):
            x, y, x2, y2 = text.get_charbox(index)
            if (
                x < zone[2] - TOLERANCE
                and x2 > zone[0] + TOLERANCE
                and y < zone[3] - TOLERANCE
                and y2 > zone[1] + TOLERANCE
                and text.get_text_range(index, 1).strip()
            ):
                return "du texte empiète sur le tracé.", True
    finally:
        text.close()
    return None, False


def check_workspaces(path, document, *, double_a5):
    names = set(document.element.body.xpath(".//w:bookmarkStart/@w:name"))
    markers = {name: match for name in names if (match := WORK_MARK.fullmatch(name))}
    if not markers:
        return []
    issues = []
    with PdfReader(path) as reader, PdfDocument(path) as pdf:
        destinations = {
            key.lstrip("/"): (number, mark.left, mark.top)
            for key, mark in reader.named_destinations.items()
            if key.lstrip("/").startswith("PepWork")
            and (number := reader.get_destination_page_number(mark)) >= 0
            and mark.left is not None
            and mark.top is not None
        }
        for name, match in sorted(markers.items()):
            source, label = int(match[1]), int(match[2])
            start = destinations.get(name)
            end = destinations.get(name[:-1] + "E")
            unit_name = name[:-1] + "U"
            unit = destinations.get(unit_name)
            if start is None or (
                match[4] == "A" and (end is None or unit_name in names and unit is None)
            ):
                issues.append(
                    WorkIssue(
                        source,
                        label,
                        "contrôle de l’espace de réponse indisponible. "
                        "Signet de position manquant dans le PDF.",
                    )
                )
                continue
            with closing(pdf[start[0]]) as page:
                column = _bounds(page, document.sections[0], start[1], double_a5)
                minimum = int(match[5]) / 20
                if match[4] == "T":
                    issue, move = _trace_issue(page, start, column, minimum)
                else:
                    issue = _blank_issue(start, end, unit, column, minimum)
                    move = False
                if issue:
                    issues.append(WorkIssue(source, label, issue, move))
    return issues
