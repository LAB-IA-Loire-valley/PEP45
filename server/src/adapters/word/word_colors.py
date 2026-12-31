import re
from colorsys import hls_to_rgb, rgb_to_hls

from docx.document import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from lxml.etree import QName, XMLSyntaxError, _Element

_THEME_SLOTS = {
    "dark1": "dk1",
    "light1": "lt1",
    "dark2": "dk2",
    "light2": "lt2",
    "hyperlink": "hlink",
    "followedHyperlink": "folHlink",
}
_MAPPING_KEYS = {
    "text1": ("t1", "dark1"),
    "background1": ("bg1", "light1"),
    "text2": ("t2", "dark2"),
    "background2": ("bg2", "light2"),
    **{f"accent{i}": (f"accent{i}", f"accent{i}") for i in range(1, 7)},
    "hyperlink": ("hyperlink", "hyperlink"),
    "followedHyperlink": ("followedHyperlink", "followedHyperlink"),
}
_RGB = re.compile(r"[0-9a-fA-F]{6}")
_HEX_BYTE = re.compile(r"[0-9a-fA-F]{2}")


def apply_grayscale_text(document: Document, parts: list[_Element]) -> None:
    palette = _theme_palette(document)
    mapping = document.settings.element.find(qn("w:clrSchemeMapping"))
    roots = [*parts, document.styles.element]
    if RT.NUMBERING in {rel.reltype for rel in document.part.rels.values()}:
        roots.append(document.part.numbering_part.element)
    for root in roots:
        for color in root.iter(qn("w:color")):
            if color.getparent().tag == qn("w:rPr"):
                _convert_color(color, palette, mapping)


def _theme_palette(document: Document) -> dict[str, str]:
    try:
        theme = document.part.part_related_by(RT.THEME)
        scheme = parse_xml(theme.blob).find(f".//{qn('a:clrScheme')}")
    except (KeyError, ValueError, XMLSyntaxError):
        return {}
    if scheme is None:
        return {}
    palette = {}
    for slot in scheme:
        if len(slot):
            rgb = slot[0].get("lastClr") or slot[0].get("val", "")
            if _RGB.fullmatch(rgb):
                palette[QName(slot).localname] = rgb
    return palette


def _convert_color(
    color: _Element, palette: dict[str, str], mapping: _Element | None
) -> None:
    rgb = color.get(qn("w:val"), "")
    theme_color = color.get(qn("w:themeColor"), "")
    mapping_key, default = _MAPPING_KEYS.get(theme_color, ("", theme_color))
    mapped = (
        mapping.get(qn(f"w:{mapping_key}"), default)
        if mapping_key and mapping is not None
        else default
    )
    theme_rgb = palette.get(_THEME_SLOTS.get(mapped, mapped))
    if theme_rgb is None and not _RGB.fullmatch(rgb):
        return
    red, green, blue = bytes.fromhex(theme_rgb or rgb)
    if theme_rgb:
        tint = color.get(qn("w:themeTint"), "")
        shade = color.get(qn("w:themeShade"), "")
        if _HEX_BYTE.fullmatch(tint) or _HEX_BYTE.fullmatch(shade):
            red, green, blue = _adjust_theme_color(red, green, blue, tint, shade)
    gray = round((299 * red + 587 * green + 114 * blue) / 1000)
    color.set(qn("w:val"), f"{gray:02X}" * 3)
    for attribute in ("themeColor", "themeTint", "themeShade"):
        color.attrib.pop(qn(f"w:{attribute}"), None)


def _adjust_theme_color(
    red: int, green: int, blue: int, tint: str, shade: str
) -> tuple[int, int, int]:
    hue, lightness, saturation = rgb_to_hls(red / 255, green / 255, blue / 255)
    if _HEX_BYTE.fullmatch(tint):
        lightness = 1 - (1 - lightness) * int(tint, 16) / 255
    else:
        lightness *= int(shade, 16) / 255
    red_tinted, green_tinted, blue_tinted = hls_to_rgb(hue, lightness, saturation)
    return round(red_tinted * 255), round(green_tinted * 255), round(blue_tinted * 255)
