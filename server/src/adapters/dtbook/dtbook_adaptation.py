"""Adapt eligible DTBook content while keeping the imported Word structure."""

import logging
from collections.abc import Callable
from io import BytesIO
from itertools import batched
from posixpath import basename
from urllib.parse import unquote

from docx.document import Document
from docx.oxml.ns import qn
from PIL import Image

from src.adapters.ai.ollama_text import MAX_INSTRUCTIONS, MAX_LENGTH
from src.adapters.dtbook.reader import DtbookImage, _name
from src.adapters.exercises.structure import INSTRUCTION
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    RasterReader,
)

type FigureReviewer = Callable[[bytes, str, tuple[str, ...]], bool]

logger = logging.getLogger(__name__)
_PLAIN_RUN = frozenset((qn("w:t"),))
_PLAIN_PARAGRAPH = frozenset((qn("w:pPr"), qn("w:r")))
_SIMPLE_STYLES = frozenset(("Normal", "List Bullet", "List Number"))


def _is_instruction(text: str) -> bool:
    return bool(INSTRUCTION.match(text)) or text.casefold().startswith(
        ("veuillez ", "vous devez ")
    )


def _xml_instruction(element) -> str:
    if element is None or _name(element) not in ("p", "li"):
        return ""
    text = " ".join("".join(element.itertext()).split())
    return text if _is_instruction(text) else ""


def _figure_context(node, references):
    ancestors = tuple(node.iterancestors())
    group = next(
        (element for element in ancestors if _name(element) == "imggroup"), None
    )
    anchor = group if group is not None else node
    identifiers = (
        node.get("id"),
        node.get("{http://www.w3.org/XML/1998/namespace}id"),
        anchor.get("id"),
        anchor.get("{http://www.w3.org/XML/1998/namespace}id"),
    )
    explicit = next((references[i] for i in identifiers if i in references), "")
    context = explicit or next(
        (text for element in ancestors if (text := _xml_instruction(element))), ""
    )
    previous = anchor.getprevious()
    while previous is not None and _name(previous) in ("img", "imggroup"):
        previous = previous.getprevious()
    if not context:
        context = _xml_instruction(previous)
    caption = group is not None and any(
        _name(child) == "caption" and "".join(child.itertext()).strip()
        for child in group
    )
    return context, caption


def _review_picture(picture, instruction, read_surya, review_figure, progress):
    filename = "".join(
        c for c in basename(unquote(picture.element.get("src", ""))) if c.isprintable()
    )[:120]
    label = f"Support visuel « {filename} » à vérifier pour « {instruction[:100]} »."
    png = BytesIO()
    with Image.open(BytesIO(picture.blob)) as source:
        source.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        rgba = source.convert("RGBA")
        raster = Image.new("RGB", rgba.size, "white")
        raster.paste(rgba, mask=rgba.getchannel("A"))
        raster.save(png, "PNG")
    image = png.getvalue()
    labels = ()
    needs_review = read_surya is None
    if read_surya is not None:
        try:
            progress("ocr")
            recognized = read_surya(image, 1, picture.width_points)
            labels = tuple(
                " ".join(word.text for word in line) for line in recognized.lines
            ) + tuple(
                " | ".join(" ".join(word.text for word in cell) for cell in row)
                for block in recognized.paragraphs or ()
                if isinstance(block, OcrTable)
                for row in block.cells
            )
            logger.info("Surya, support DTBook : %s ligne(s) lue(s).", len(labels))
            needs_review = recognized.needs_layout_review
        except OcrError:
            needs_review = True
    if review_figure is not None:
        try:
            progress("vision")
            confirmed = review_figure(image, instruction, labels)
            return (label,) if needs_review or not confirmed else ()
        except OcrError:
            pass
    return (label,)


def adapt_dtbook(
    document: Document,
    *,
    images: list[DtbookImage],
    simplify: bool,
    read_surya: RasterReader | None,
    review_figure: FigureReviewer | None,
    adapt_text: Callable[[OcrPage], OcrPage] | None,
    progress: Callable[[str], None],
) -> tuple[str, ...]:
    alerts = []
    instructions = []
    references = {}
    if images:
        root = images[0].element.getroottree().getroot()
        for link in root.xpath(".//*[local-name()='a'][starts-with(@href, '#')]"):
            target = unquote(link.get("href")[1:])
            for ancestor in link.iterancestors():
                if text := _xml_instruction(ancestor):
                    references.setdefault(target, text)
                    break
    for picture in images:
        context, has_caption = _figure_context(picture.element, references)
        if not context or (has_caption and picture.element.get("alt", "").strip()):
            continue
        alerts.extend(
            _review_picture(picture, context, read_surya, review_figure, progress)
        )

    if simplify:
        for block in document.paragraphs:
            text = block.text.strip()
            if (
                block.style.name in _SIMPLE_STYLES
                and len(text) <= MAX_LENGTH
                and _is_instruction(text)
                and all(child.tag in _PLAIN_PARAGRAPH for child in block._p)
                and all(
                    child.tag in _PLAIN_RUN for run in block.runs for child in run._r
                )
            ):
                instructions.append((block, text))

    if instructions and adapt_text is None:
        alerts.append(
            "Simplification des consignes indisponible. Texte source conservé."
        )
    if adapt_text is not None:
        for index, batch in enumerate(batched(instructions, MAX_INSTRUCTIONS), 1):
            page = OcrPage(
                index,
                (),
                paragraphs=tuple(
                    OcrParagraph((OcrWord(text, False),), "instruction")
                    for _, text in batch
                ),
            )
            progress("language")
            result = adapt_text(page)
            if result.needs_layout_review:
                alerts.append("Une reformulation de consigne demande une relecture.")
            for (paragraph, source), changed in zip(
                batch, result.paragraphs or (), strict=True
            ):
                text = " ".join(word.text for word in changed.words)
                if text != source:
                    paragraph.runs[0].text = text
                    for run in paragraph.runs[1:]:
                        run.text = ""
    return tuple(dict.fromkeys(alerts))
