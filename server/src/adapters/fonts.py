"""Enumerate locally installed font families without a network dependency."""

import subprocess
from functools import lru_cache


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


@lru_cache(maxsize=64)
def font_file(family: str, bold: bool, italic: bool = False) -> str | None:
    pattern = (
        family + (":weight=bold" if bold else "") + (":slant=italic" if italic else "")
    )
    try:
        return (
            subprocess.check_output(
                ["fc-match", "--format=%{file}", "--", pattern], text=True, timeout=5
            ).strip()
            or None
        )
    except (OSError, subprocess.SubprocessError):
        return None
