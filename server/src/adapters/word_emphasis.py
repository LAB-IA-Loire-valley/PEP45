import re
from collections.abc import Iterable

from docx.document import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml.etree import _Element

from src.domain.emphasis import REFERENCE, REFERENCE_SPACES, has_source_reference
from src.domain.profiles import EmphasisRendering, ProfileSettings, SourceEmphasis

_INSTRUCTION = re.compile(
    r"^\s*(?:\d+[.):]\s*)?(?:(?:tu dois|vous devez|il faut|veuillez) +)?"
    r"(?:accorde|associe|barre|cherche|classe|coche|colorie|"
    r"complète|écris|entoure|explique|identifie|indique|lis|observe|recopie|"
    r"récris|réécris|relève|remplace|repère|retrouve|sépare|souligne|surligne|trouve)"
    r"(?:r|z)?\b",
    re.IGNORECASE,
)
REVIEW_EMPHASIS = (
    "Repères pédagogiques · vérifier la consigne et les mots marqués dans la source."
)
_MARKS: tuple[SourceEmphasis, ...] = ("bold", "underline")
_FEMININE = {"lettre", "phrase", "syllabe"}


def adapt_source_emphasis(
    document: Document,
    settings: ProfileSettings,
    *,
    elements: Iterable[_Element] | None = None,
    native_word: bool = True,
) -> bool:
    paragraphs = (
        list(document.element.body.iter(qn("w:p")))
        if elements is None
        else [p for element in elements for p in element.iter(qn("w:p"))]
    )
    allowed = set(paragraphs)
    bold = settings.bold_emphasis
    underline = settings.source_underline_emphasis
    requested = {"bold": bold, "underline": underline}
    review = False
    for element in paragraphs:
        instruction = Paragraph(element, document)
        text = instruction.text.translate(REFERENCE_SPACES)
        matches = list(REFERENCE.finditer(text))
        referenced = [_source_mark(match) for match in matches]
        if not any(
            requested[mark] != "preserve" or (mark == "bold" and settings.bold)
            for mark in referenced
        ):
            continue
        nodes = [
            node for run in instruction.runs for node in run._element.findall(qn("w:t"))
        ]
        support = element.getnext()
        while (
            support in allowed
            and not Paragraph(support, document).text.strip()
            and not support.xpath(".//w:drawing | .//w:br | .//w:sectPr")
        ):
            support = support.getnext()
        changes = None
        if (
            _INSTRUCTION.match(text)
            and support in allowed
            and "".join(node.text or "" for node in nodes) == instruction.text
            and len(set(referenced)) == len(referenced)
            and not ("bold" in referenced and bold == "preserve" and settings.bold)
        ):
            changes = _run_changes(
                Paragraph(support, document), referenced, requested, native_word
            )
        if changes is None:
            runs = [run for run in instruction.runs if run.text]
            if runs:
                document.add_comment(
                    runs, text=f"À relire — {REVIEW_EMPHASIS}", author="PEP45"
                )
            review = True
            continue
        for match, mark in reversed(list(zip(matches, referenced, strict=True))):
            if requested[mark] != "preserve":
                _replace_text(
                    nodes, *match.span("format"), _label(match, requested[mark])
                )
        for run, marks in changes:
            for mark in marks:
                setattr(run, mark, False)
            for mark in marks:
                _render(run, requested[mark])
    return review


def _source_mark(match: re.Match[str]) -> SourceEmphasis:
    return "bold" if match["bold"] else "underline"


def _label(match: re.Match[str], rendering: EmphasisRendering) -> str:
    item = match["item"].lower()
    ending = ("e" if item.rstrip("s") in _FEMININE else "") + (
        "s" if item.endswith("s") else ""
    )
    stem = {"box": "encadré", "underline": "souligné", "black_highlight": "surligné"}
    value = stem[rendering] + ending
    if rendering == "black_highlight":
        value += " en noir"
    return value.upper() if match["format"].isupper() else value


def _run_changes(
    support: Paragraph,
    referenced: list[SourceEmphasis],
    requested: dict[SourceEmphasis, EmphasisRendering],
    native_word: bool,
) -> list[tuple[Run, tuple[SourceEmphasis, ...]]] | None:
    if (
        support.paragraph_format.page_break_before
        or _INSTRUCTION.match(support.text)
        or has_source_reference(support.text)
        or "".join(run.text for run in support.runs) != support.text
    ):
        return None
    runs = [run for run in support.runs if any(c.isalnum() for c in run.text)]
    values = {
        mark: [_has_mark(run, support, mark, native_word) for run in runs]
        for mark in _MARKS
    }
    if any(
        True not in values[mark] or False not in values[mark] or None in values[mark]
        for mark in referenced
    ):
        return None
    replacements = {
        mark: requested[mark] for mark in referenced if requested[mark] != "preserve"
    }
    final_bold = replacements.get("bold", "bold")
    final_underline = replacements.get("underline", "underline")
    if final_bold == final_underline:
        if final_underline == "underline" and any(
            bold is not True and underline is None
            for bold, underline in zip(values["bold"], values["underline"], strict=True)
        ):
            return None
        if (
            all(any(values[mark]) for mark in _MARKS)
            and values["bold"] != values["underline"]
        ):
            return None
    return [
        (run, tuple(mark for mark in replacements if values[mark][index]))
        for index, run in enumerate(runs)
    ]


def _style_chain(style):
    visited = set()
    while style is not None and style.style_id not in visited:
        visited.add(style.style_id)
        yield style
        style = style.base_style


def _has_mark(
    run: Run, paragraph: Paragraph, mark: SourceEmphasis, native_word: bool
) -> bool | None:
    direct = getattr(run, mark)
    if direct is not None:
        return bool(direct)
    if not native_word:
        return None
    styles = (*_style_chain(run.style), *_style_chain(paragraph.style))
    if mark == "bold":
        return sum(style.font.bold is True for style in styles) % 2 == 1
    return next(
        (
            bool(style.font.underline)
            for style in styles
            if style.font.underline is not None
        ),
        False,
    )


def _render(run: Run, rendering: EmphasisRendering) -> None:
    if rendering == "box":
        _frame_run(run)
    elif rendering == "underline":
        run.underline = True
    else:
        _black_highlight(run)


def _black_highlight(run: Run) -> None:
    run.font.highlight_color = None
    run.font.color.rgb = RGBColor.from_string("FFFFFF")
    properties = run._element.get_or_add_rPr()
    existing = properties.find(qn("w:shd"))
    if existing is not None:
        properties.remove(existing)
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), "000000")
    properties.insert_element_before(
        shading,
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
