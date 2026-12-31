"""Enumerate locally installed font families without a network dependency."""

import subprocess
from dataclasses import dataclass
from functools import lru_cache

from PIL import ImageFont


@lru_cache(maxsize=1)
def list_fonts():
    installed = set()
    try:
        result = subprocess.run(
            ["fc-list", "--format=%{family}\\n"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        installed = {
            family.strip()
            for line in result.stdout.splitlines()
            for family in line.split(",")
            if family.strip() and len(family.strip()) <= 120 and family.isprintable()
        }
    except (OSError, subprocess.SubprocessError):
        pass
    return [
        {"family": name, "installed": name in installed}
        for name in sorted(
            installed | {"Arial", "Luciole", "Verdana"}, key=str.casefold
        )
    ]


@dataclass(frozen=True)
class ResolvedFont:
    requested: str
    family: str
    style: str
    path: str

    @property
    def exact(self) -> bool:
        return any(
            self.requested.casefold() == name.strip().casefold()
            for name in self.family.split(",")
        )


@lru_cache(maxsize=64)
def resolve_font(
    family: str, bold: bool = False, italic: bool = False
) -> ResolvedFont | None:
    pattern = (
        family + (":weight=bold" if bold else "") + (":slant=italic" if italic else "")
    )
    try:
        value = (
            subprocess.check_output(
                ["fc-match", "--format=%{family}\t%{style}\t%{file}", "--", pattern],
                text=True,
                timeout=5,
            )
            .strip()
            .split("\t")
        )
        return ResolvedFont(family, *value) if len(value) == 3 and all(value) else None
    except (OSError, subprocess.SubprocessError):
        return None


def font_file(family: str, bold: bool, italic: bool = False) -> str | None:
    match = resolve_font(family, bold, italic)
    return match.path if match else None


@lru_cache(maxsize=64)
def measurement_font(family: str, size: float, bold: bool, italic: bool):
    """Measure at four pixels per point for Word layout."""
    path = font_file(family, bold, italic)
    sample_size = round(4 * size)
    try:
        style = ("Bold" if bold else "") + ("Oblique" if italic else "")
        fallback = f"DejaVuSans-{style}.ttf" if style else "DejaVuSans.ttf"
        return ImageFont.truetype(path or fallback, sample_size)
    except OSError:
        return ImageFont.load_default(size=sample_size)
