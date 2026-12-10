import re

from docx.document import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.styles.style import CharacterStyle
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml.etree import _Element

_INSTRUCTION = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?:accorde|associe|barre|cherche|classe|coche|colorie|"
    r"complète|écris|entoure|explique|identifie|indique|lis|observe|recopie|"
    r"récris|réécris|relève|remplace|repère|retrouve|sépare|souligne|surligne|trouve)\b",
    re.IGNORECASE,
)
_REFERENCE = re.compile(
    r"\bmots[ \u00a0\u202f]+(?P<format>(?:écrits[ \u00a0\u202f]+)?en[ \u00a0\u202f]+gras)\b",
    re.IGNORECASE,
)
_REVIEW = (
    "À relire — Vérifiez quels mots sont en gras dans le document source, "
    "puis adaptez leur repère et la consigne."
)


def frame_source_bold(document: Document, *, has_source_styles: bool) -> None:
    for element in document.element.body.iter(qn("w:p")):
        instruction = Paragraph(element, document)
        text = instruction.text
        references = list(_REFERENCE.finditer(text))
        if not references:
            continue

        text_nodes = [
            node for run in instruction.runs for node in run._element.findall(qn("w:t"))
        ]
        if (
            has_source_styles
            and len(references) == 1
            and _INSTRUCTION.match(text)
            and "".join(node.text or "" for node in text_nodes) == text
        ):
            highlighted_runs = _source_targets(instruction, document)
            if highlighted_runs:
                match = references[0]
                replacement = "ENCADRÉS" if match["format"].isupper() else "encadrés"
                _replace_text(text_nodes, *match.span("format"), replacement)
                for run in highlighted_runs:
                    _frame_run(run)
                continue
        runs = [run for run in instruction.runs if run.text]
        if runs:
            document.add_comment(runs, text=_REVIEW, author="PEP45")


def _source_targets(instruction: Paragraph, document: Document) -> list[Run]:
    next_element = instruction._element.getnext()
    if next_element is None or next_element.tag != qn("w:p"):
        return []
    support = Paragraph(next_element, document)
    if (
        _style_bold(support.style)
        or _INSTRUCTION.match(support.text)
        or _REFERENCE.search(support.text)
        or "".join(run.text for run in support.runs) != support.text
    ):
        return []
    text_runs = [run for run in support.runs if any(c.isalnum() for c in run.text)]
    source_bold = [
        run
        for run in text_runs
        if run.bold is True or (run.bold is None and _style_bold(run.style))
    ]
    return source_bold if len(source_bold) < len(text_runs) else []


def _style_bold(style: CharacterStyle | None) -> bool:
    bold = False
    visited = set()
    while style is not None and style.style_id not in visited:
        if style.font.bold:
            bold = not bold
        visited.add(style.style_id)
        style = style.base_style
    return bold


def _replace_text(
    nodes: list[_Element], start: int, end: int, replacement: str
) -> None:
    offset = 0
    for node in nodes:
        contents = node.text or ""
        next_offset = offset + len(contents)
        if offset < end and start < next_offset:
            left = max(0, start - offset)
            right = min(len(contents), end - offset)
            node.text = contents[:left] + replacement + contents[right:]
            if node.text != node.text.strip():
                node.set(qn("xml:space"), "preserve")
            replacement = ""
        offset = next_offset
        if offset >= end:
            break


def _frame_run(run: Run) -> None:
    run.bold = False
    properties = run._element.get_or_add_rPr()
    existing = properties.find(qn("w:bdr"))
    if existing is not None:
        properties.remove(existing)
    border = OxmlElement("w:bdr")
    border.set(qn("w:val"), "single")
    border.set(qn("w:sz"), "8")
    border.set(qn("w:space"), "1")
    border.set(qn("w:color"), "000000")
    properties.insert_element_before(
        border,
        "w:shd",
        "w:fitText",
        "w:vertAlign",
        "w:rtl",
        "w:cs",
        "w:em",
        "w:lang",
        "w:eastAsianLayout",
        "w:specVanish",
        "w:oMath",
        "w:rPrChange",
    )
