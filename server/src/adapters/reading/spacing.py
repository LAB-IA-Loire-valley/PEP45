"""Reconcile word boundaries without changing the source characters."""

import re
from dataclasses import replace

from src.adapters.reading.source_reading import align_spans

MEASUREMENT = re.compile(r"\d[ \u00a0\u202f]*(?P<unit>[A-Za-zµΩ°]+(?:[²³])?)")


def boundaries(text):
    """Index spaces by the number of preceding non-space characters."""
    positions = {}
    offset = 0
    for match in re.finditer(r"\s+|\S+", text):
        token = match[0]
        if token.isspace():
            positions[offset] = token
        else:
            offset += len(token)
    return positions


def with_boundaries(text, positions):
    letters = "".join(text.split())
    return "".join(
        positions.get(i, "") + c for i, c in enumerate(letters)
    ) + positions.get(len(letters), "")


def close_overlapping_letters(word, glyphs):
    """Some fonts encode a space inside a word even when two glyphs overlap."""
    if not glyphs or not any(c.isspace() for c in word.text):
        return word
    letters = "".join(word.text.split())
    if len(letters) != len(glyphs):
        return word
    positions = boundaries(word.text)
    for i in tuple(positions):
        if (
            0 < i < len(letters)
            and letters[i - 1].isalpha()
            and letters[i].isalpha()
            and glyphs[i - 1][1] > glyphs[i][0]
            and glyphs[i - 1][0] < glyphs[i][0]
        ):
            positions.pop(i)
    text = with_boundaries(word.text, positions)
    if text == word.text:
        return word
    return replace(word, text=text, source_spans=align_spans(text, (word,)))


def _gaps(rows, glyph_bounds, letters):
    gaps = {}
    offset = 0
    wide = set()
    short_fragments = set()
    for row in rows:
        row_start = offset
        if offset:
            # A change of baseline is independent evidence of a separation.
            gaps[offset] = 0.23
        previous = None
        previous_size = 0
        for word in row:
            chars = "".join(word.text.split())
            if previous and min(previous_size, len(chars)) <= 2:
                short_fragments.add(offset)
            previous_size = len(chars)
            positions = glyph_bounds.get(word)
            height = word.box.bottom - word.box.top
            if not positions or not height:
                previous = None
                offset += len(chars)
                continue
            for left, right in positions:
                if previous:
                    prior_right, prior_height = previous
                    gaps[offset] = (left - prior_right) / max(height, prior_height)
                previous = right, height
                offset += 1
        separators = {
            i
            for i in range(row_start + 1, offset)
            if gaps.get(i, 0) >= 1.25
            and letters[i - 1].isalpha()
            and letters[i].isalpha()
        }
        if len(separators) >= 2:
            wide.update(separators)
            if row_start:
                wide.add(row_start)
    return gaps, wide, short_fragments


def _display_letters(hint, source, gaps):
    """A heading can be drawn as one PDF object per capital letter."""
    groups = []
    offset = 0
    for token in hint.split():
        internal = range(offset + 1, offset + len(token))
        if (
            len(token) >= 2
            and token.isalpha()
            and token.isupper()
            and all(i in source and 0 <= gaps.get(i, 1) <= 0.5 for i in internal)
        ):
            groups.append(internal)
        offset += len(token)
    if not any(len(group) >= 3 for group in groups):
        return set()
    return {i for group in groups for i in group}


def reconcile_spaces(native, hint, rows, glyph_bounds):
    """Only letter boundaries can change. Return native text and an optional alternative."""
    letters = "".join(native.split())
    if not hint or letters.replace("’", "'") != "".join(hint.split()).replace("’", "'"):
        return native, None
    source = boundaries(native)
    visual = boundaries(hint)
    gaps, wide, short_fragments = _gaps(rows, glyph_bounds, letters)
    if (
        not any((i in source) != (i in visual) for i in range(1, len(letters)))
        and not wide
    ):
        return native, None
    protected = set()
    for measurement in MEASUREMENT.finditer(native):
        begin, end = measurement.span("unit")
        offset = len("".join(native[:begin].split()))
        protected.update(range(offset + 1, offset + end - begin))
    joined = _display_letters(hint, source, gaps)
    disputed = set()
    for i in range(1, len(letters)):
        # A visible space next to a unit or multiplication sign must survive
        # even when the native text object contains the entire expression.
        if (
            i in visual
            and i not in source
            and (
                letters[i - 1].isdigit()
                and (letters[i].isalpha() or letters[i] in "€%°×")
                or letters[i].isdigit()
                and letters[i - 1] in "x×"
            )
        ):
            source[i] = " "
        if i in protected or not (letters[i - 1].isalpha() and letters[i].isalpha()):
            continue
        gap = gaps.get(i)
        if i in joined:
            source.pop(i)
        elif i in wide:
            source[i] = "\u2003"
        elif (i in source) != (i in visual):
            if gap is not None and gap >= 0.23:
                source[i] = " "
            elif gap is not None and (
                gap <= 0.09 or i in short_fragments and i in source and gap <= 0.20
            ):
                source.pop(i, None)
            else:
                disputed.add(i)
    if not disputed:
        return with_boundaries(native, source), None
    alternative = source.copy()
    for i in disputed:
        if i in visual:
            alternative[i] = " "
        else:
            alternative.pop(i, None)
    return with_boundaries(native, source), with_boundaries(native, alternative)
