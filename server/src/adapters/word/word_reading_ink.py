"""Track generated foreground colors across a Word edit and reimport."""

import re
from io import BytesIO

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.text.run import Run

from src.adapters.word.word_pagination import bookmark_ids

_MARK = re.compile(r"PEPInk_(\d+)_([0-9A-F]{6})_(.*)")
_THEMES = (
    "dark1",
    "light1",
    "dark2",
    "light2",
    "accent1",
    "accent2",
    "accent3",
    "accent4",
    "accent5",
    "accent6",
    "hyperlink",
    "followedHyperlink",
    "background1",
    "text1",
    "background2",
    "text2",
    "none",
)


def _encode(node):
    if node is None:
        return "N"
    value = node.get(qn("w:val"), "auto")
    theme = node.get(qn("w:themeColor"))
    if theme not in _THEMES:
        return f"R{value}"
    shade = node.get(qn("w:themeShade"), "ZZ")
    tint = node.get(qn("w:themeTint"), "ZZ")
    return f"T{_THEMES.index(theme):02X}{shade}{tint}{value}"


def _restore(props, node, saved):
    if saved == "N":
        props.remove(node)
    elif re.fullmatch(r"R(?:auto|[0-9a-f]{6})", saved, re.I):
        node.set(qn("w:val"), saved[1:])
    elif re.fullmatch(
        r"T[0-9a-f]{2}(?:ZZ|[0-9a-f]{2}){2}(?:auto|[0-9a-f]{6})", saved, re.I
    ):
        index = int(saved[1:3], 16)
        if index < len(_THEMES):
            node.set(qn("w:val"), saved[7:])
            node.set(qn("w:themeColor"), _THEMES[index])
            if saved[3:5] != "ZZ":
                node.set(qn("w:themeShade"), saved[3:5])
            if saved[5:7] != "ZZ":
                node.set(qn("w:themeTint"), saved[5:7])


def apply_generated_color(run, color, identifier):
    props = run._r.get_or_add_rPr()
    saved = _encode(props.find(qn("w:color")))
    run.font.color.rgb = RGBColor.from_string(color)
    node = props.find(qn("w:color"))
    for attribute in ("themeShade", "themeTint"):
        node.attrib.pop(qn(f"w:{attribute}"), None)
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:name"), f"PEPInk_{identifier}_{color.upper()}_{saved}")
    stop = OxmlElement("w:bookmarkEnd")
    for marker in (start, stop):
        marker.set(qn("w:id"), str(identifier))
    run._r.addprevious(start)
    run._r.addnext(stop)


def clear_generated_ink(document):
    root = document.element
    ends = {node.get(qn("w:id")): node for node in root.xpath(".//w:bookmarkEnd")}
    for start in root.xpath(".//w:bookmarkStart"):
        match = _MARK.fullmatch(start.get(qn("w:name"), ""))
        if not match:
            continue
        end = ends.get(start.get(qn("w:id")))
        if end is not None and end.getparent() is start.getparent():
            siblings = list(start.itersiblings())
            for item in siblings[: siblings.index(end)] if end in siblings else ():
                if item.tag != qn("w:r") or item.rPr is None:
                    continue
                color = item.rPr.find(qn("w:color"))
                if (
                    color is not None
                    and color.get(qn("w:val"), "").upper() == match[2]
                    and color.get(qn("w:themeColor")) is None
                ):
                    _restore(item.rPr, color, match[3])
        if end is not None:
            end.getparent().remove(end)
        start.getparent().remove(start)


def clear_generated_phoneme_styles(document):
    for element in document.element.body.xpath(".//w:r[w:rPr/w:rStyle]"):
        run = Run(element, document)
        seen = set()
        while (
            run.style.name.startswith("PEP45 phonème /")
            and run.style.base_style
            and run.style.style_id not in seen
        ):
            seen.add(run.style.style_id)
            name = run.style.name.split(" · ")
            run.style = run.style.base_style
            if (
                len(name) == 4
                and name[1] in ("bold", "underline")
                and getattr(run, name[1]) is None
            ):
                setattr(
                    run,
                    name[1],
                    {"oui": True, "non": False, "hérité": None}.get(name[3]),
                )


def document_for_line_ink(source, preserve_source):
    document = Document(source)
    identifiers = bookmark_ids(document)
    used = False
    ink_ids = set()
    for paragraph in document.element.body.xpath(".//w:p"):
        for element in list(paragraph):
            name = element.get(qn("w:name"), "")
            identifier = element.get(qn("w:id"))
            if element.tag == qn("w:bookmarkStart") and _MARK.fullmatch(name):
                ink_ids.add(identifier)
            elif element.tag == qn("w:bookmarkEnd"):
                ink_ids.discard(identifier)
            elif element.tag in (qn("w:r"), qn("w:hyperlink")):
                runs = (
                    (element,)
                    if element.tag == qn("w:r")
                    else element.findall(qn("w:r"))
                )
                rel = (
                    document.part.rels.get(element.get(qn("r:id")))
                    if element.tag == qn("w:hyperlink")
                    else None
                )
                generated_arc = (
                    rel
                    and rel.is_external
                    and rel.target_ref.startswith("https://pep45.invalid/reading-arc/")
                )
                if (ink_ids or preserve_source or generated_arc) and any(
                    _dark_color(run) for run in runs
                ):
                    first, last = next(identifiers), next(identifiers)
                    _point(element, f"PepLineInk{first}B", first, after=False)
                    _point(element, f"PepLineInk{first}E", last, after=True)
                    used = True
        ink_ids.clear()
    if not used:
        return None
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def _point(element, name, identifier, *, after):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(identifier))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(identifier))
    if after:
        element.addnext(start)
    else:
        element.addprevious(start)
    start.addnext(end)


def _dark_color(run):
    color = run.find(f"{qn('w:rPr')}/{qn('w:color')}")
    if color is None or color.get(qn("w:themeColor")):
        return False
    value = color.get(qn("w:val"), "")
    return bool(
        re.fullmatch(r"[0-9A-Fa-f]{6}", value) and max(bytes.fromhex(value)) <= 40
    )
