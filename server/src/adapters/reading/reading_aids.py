"""Apply conservative, local reading annotations to editable Word text."""

import json
import re
import subprocess
import unicodedata
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml.ns import qn
from docx.text.run import Run

from src.adapters.word.word_arcs import arc_bookmark_ids, mark_arc
from src.adapters.word.word_reading_ink import apply_generated_color

_ANALYZER = Path(__file__).resolve().parents[3] / "reading-engine" / "analyze.mjs"
_WORD = re.compile(r"(?<![\w])[^\W\d_]+(?:[’'-][^\W\d_]+)*(?![\w])")
_PROTECTED = re.compile(
    r"_{2,}|[…]|\.{3,}|/[^/\s]{1,6}/|\b(?:phonème|graphème|syllabe|lettre)s?\b",
    re.IGNORECASE,
)
_EXERCISE = re.compile(
    r"^\s*(?:\d+[.)]?\s*)?(?:entoure|réécris|surligne|souligne|colorie|repère|complète|"
    r"coche|écris|relie|retrouve|sépare|observe|recopie|cherche|trouve)\b",
    re.IGNORECASE,
)
_GEOMETRY_LABEL = re.compile(r"\[[A-Z]{1,3}\]|\([A-Z]{1,3}\)")
_SOUND_EXERCISE = re.compile(r"\b(?:le son|les sons)\b", re.IGNORECASE)
# Isolated-word phonemization does not determine the intended pronunciation.
_AMBIGUOUS = frozenset(
    {
        "est",
        "couvent",
        "fils",
        "violent",
        "plus",
        "tous",
        "os",
        "sens",
        "as",
        "contents",
        "portions",
        "vers",
        "second",
        "six",
        "dix",
        "ferment",
    }
)
_SOUNDS = {
    "g": "g",
    "g_u": "g",
    "f_ph": "f",
    "s^": "ʃ",
    "s^_ch": "ʃ",
    "z^": "ʒ",
    "n~": "ɲ",
    "g~": "ŋ",
    "z^_g": "ʒ",
    "r": "ʁ",
    "e^": "ɛ",
    "e^_comp": "ɛ",
    "o_ouvert": "ɔ",
    "a~": "ɑ̃",
    "e~": "ɛ̃",
    "o~": "ɔ̃",
    "x~": "œ̃",
    "x": "ø",
    "x^": "œ",
    "q": "ə",
    "q_caduc": "ə",
    "8": "ɥ",
    "e_comp": "e",
    "o_comp": "o",
    "k_qu": "k",
    "k_ch": "k",
    "y": "y",
    "s_c": "s",
    "s_t": "s",
    "z_s": "z",
    "z_x": "z",
}
_SILENT = {"#", "#_h_muet", "#_h_aspire", "verb_3p", "q_caduc"}


class ReadingAnalysisUnavailable(ValueError):
    """The configured linguistic engine could not return validated data."""


def analyze_batch(words):
    """Call the installed, pinned WASM analyzer once per bounded batch."""
    result = {}
    for start in range(0, len(words), 3000):
        batch = words[start : start + 3000]
        try:
            process = subprocess.run(
                ["node", "--experimental-wasm-modules", str(_ANALYZER)],
                input=json.dumps(batch),
                text=True,
                encoding="utf-8",
                capture_output=True,
                check=True,
                timeout=45,
            )
            output = json.loads(process.stdout)
            if not isinstance(output, dict) or set(output) != set(batch):
                raise ValueError
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            raise ReadingAnalysisUnavailable(
                "Analyse des aides à la lecture indisponible sur le serveur."
            ) from error
        result.update(output)
    return result


@dataclass(frozen=True)
class Mark:
    color: str | None = None
    sound: str | None = None
    style: str | None = None


def _word_key(text):
    return unicodedata.normalize("NFC", text).casefold().replace("’", "'")


def _word_matches(text):
    labels = {match.start() + 1 for match in _GEOMETRY_LABEL.finditer(text)}
    return (match for match in _WORD.finditer(text) if match.start() not in labels)


def _anchorable(word):
    # The analyzer may normalize a compound, and its pronunciation in isolation
    # can differ. Keep such words intact until their offsets can be verified.
    return word.isalpha() and _word_key(word) not in _AMBIGUOUS


def _context_entry(text, match):
    word = _word_key(match[0])
    if word not in ("couvent", "fils"):
        return None
    before = _word_key(text[max(0, match.start() - 70) : match.start()])
    after = _word_key(text[match.end() : match.end() + 55])
    if word == "couvent":
        if re.search(r"\b(?:du|au|un|ce|le)\s+$", before):
            splits = (("k", "c"), ("u", "ou"), ("v", "v"), ("a~", "en"), ("#", "t"))
        elif re.search(
            r"\b(?:ils|elles|les poules(?: du couvent)?|les oiseaux)\s+$", before
        ):
            splits = (("k", "c"), ("u", "ou"), ("v", "v"), ("verb_3p", "ent"))
        else:
            return None
        lengths = (3, 4)
    else:
        if re.match(
            r"\s+(?:à (?:coudre|broder)|de (?:coton|laine|cuivre)|électriques|conducteurs)\b",
            after,
        ):
            splits = (("f", "f"), ("i", "i"), ("l", "l"), ("#", "s"))
        elif re.match(r"\s+(?:aînés?|cadets?|adoptifs?)\b", after):
            splits = (("f", "f"), ("i", "i"), ("#", "l"), ("s", "s"))
        else:
            return None
        lengths = (4,)
    source = match[0]
    position = 0
    phonemes = []
    for code, spelling in splits:
        end = position + len(spelling)
        phonemes.append([code, source[position:end]])
        position = end
    syllables = []
    position = 0
    for length in lengths:
        syllables.append(source[position : position + length])
        position += length
    return {"syllables": syllables, "phonemes": phonemes}


def _groups(paragraph):
    group = []
    for node in paragraph._p:
        if node.tag == qn("w:r") and all(
            element.tag in (qn("w:t"), qn("w:rPr")) for element in node
        ):
            run = Run(node, paragraph)
            if run.text and run.font.highlight_color != WD_COLOR_INDEX.YELLOW:
                group.append(run)
                continue
        if group:
            yield group
            group = []
    if group:
        yield group


def _gray(color):
    r, g, b = bytes.fromhex(color)
    level = round(0.2126 * r + 0.7152 * g + 0.0722 * b)
    return f"{level:02X}" * 3


def _segments(text, parts):
    """Accept an exact partition and map it onto offsets in the original."""
    if (
        not isinstance(parts, list)
        or not parts
        or any(not isinstance(part, str) or not part for part in parts)
    ):
        return ()
    if "".join(parts) != text:
        return ()
    bounds = []
    start = 0
    for part in parts:
        end = start + len(part)
        bounds.append((start, end))
        start = end
    return tuple(bounds)


def _needs_analyzer(aids):
    return aids.color_mode == "syllables" or bool(
        aids.arcs or aids.silent_color or aids.phonemes
    )


def unresolved_words(text, aids):
    if not _needs_analyzer(aids):
        return []
    return list(
        dict.fromkeys(
            match[0]
            for match in _word_matches(text)
            if not _anchorable(match[0]) and _context_entry(text, match) is None
        )
    )


def preview_annotations(text, aids, grayscale):
    words = dict.fromkeys(
        match[0] for match in _word_matches(text) if _anchorable(match[0])
    )
    protected = _PROTECTED.search(text) or _EXERCISE.match(text)
    entries = (
        analyze_batch(list(words))
        if words and _needs_analyzer(aids) and not protected
        else {}
    )
    rules = {rule.sound: rule for rule in aids.phonemes}
    marks, arcs = (
        ([Mark()] * len(text), {})
        if protected
        else _marks(text, aids, entries, rules, 0)
    )
    arc_color = _gray(aids.arc_color) if grayscale else aids.arc_color
    boundaries = sorted(
        {
            0,
            len(text),
            *arcs,
            *(left + len(syllable) for left, syllable in arcs.items()),
        }
    )
    groups = []
    for left, right in zip(boundaries, boundaries[1:]):
        parts = []
        for mark, chars in groupby(
            zip(marks[left:right], text[left:right]), key=lambda item: item[0]
        ):
            parts.append(
                {
                    "text": "".join(char for _, char in chars),
                    "color": _gray(mark.color)
                    if grayscale and mark.color
                    else mark.color,
                    "style": mark.style,
                }
            )
        groups.append({"parts": parts, "arc": arc_color if left in arcs else None})
    return {
        "words": groups,
        "unresolved": [] if protected else unresolved_words(text, aids),
        "protected": bool(protected),
    }


def _marks(text, aids, entries, rules, first_word):
    marks = [Mark()] * len(text)
    arcs = {}
    for index, match in enumerate(_word_matches(text), first_word):
        word = match[0]
        start, end = match.span()
        if aids.color_mode == "words":
            color = aids.palette[(index // aids.cadence) % len(aids.palette)]
            marks[start:end] = [Mark(color=color)] * len(word)
        entry = entries.get(word) or _context_entry(text, match)
        if not isinstance(entry, dict):
            continue
        for syllable, (left, right) in enumerate(
            _segments(word, entry.get("syllables"))
        ):
            if aids.arcs:
                arcs[start + left] = word[left:right]
            if aids.color_mode == "syllables" and index % aids.cadence == 0:
                color = aids.palette[syllable % len(aids.palette)]
                marks[start + left : start + right] = [Mark(color=color)] * (
                    right - left
                )
        parts = entry.get("phonemes")
        if not isinstance(parts, list) or not all(
            isinstance(part, list) and len(part) == 2 and isinstance(part[0], str)
            for part in parts
        ):
            continue
        bounds = _segments(word, [part[1] for part in parts])
        for (code, _), (left, right) in zip(parts, bounds):
            sound = _SOUNDS.get(code, code)
            rule = (
                rules.get(sound) if code != "wa" else rules.get("w") or rules.get("a")
            )
            if rule:
                sound = rule.sound
            base = marks[start + left : start + right]
            if code in _SILENT and aids.silent_color:
                chosen = [replace(mark, color=aids.silent_color) for mark in base]
            elif rule:
                chosen = [
                    Mark(rule.color or mark.color, sound, rule.style) for mark in base
                ]
            else:
                continue
            marks[start + left : start + right] = chosen
    return marks, arcs


def _add_style(document, run, sound, style):
    original = run.style
    state = {True: "oui", False: "non", None: "hérité"}[getattr(run, style)]
    name = f"PEP45 phonème /{sound}/ · {style} · {original.style_id} · {state}"
    if name not in document.styles:
        changed = document.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        changed.base_style = original
        if style == "bold":
            changed.font.bold = True
        else:
            changed.font.underline = True
    run.style = document.styles[name]
    if style == "bold":
        run.bold = None
    else:
        run.underline = None


def _apply_group(
    document, group, text, settings, entries, rules, first_word, bookmark_ids
):
    aids = settings.reading_aids
    marks, arcs = _marks(text, aids, entries, rules, first_word)
    arc_ends = {start + len(syllable) for start, syllable in arcs.items()}
    arc_boundaries = set(arcs) | arc_ends
    starts = {}
    ends = {}
    protected_ranges = []
    offset = 0
    paragraph = group[0]._parent
    for original in group:
        source = original.text
        end = offset + len(source)
        protected = (
            bool(original._r.xpath('./w:rPr/w:bdr | ./w:rPr/w:shd[@w:fill="000000"]'))
            or original.underline is True
            and "underline"
            in (settings.bold_emphasis, settings.source_underline_emphasis)
            or aids.preserve_source
            and (
                original.font.color.type is not None
                or original.style.font.color.type is not None
            )
        )
        if protected:
            protected_ranges.append((offset, end))
        if protected or (
            not any(mark != Mark() for mark in marks[offset:end])
            and not any(offset <= i <= end for i in arc_boundaries)
        ):
            offset = end
            continue
        boundaries = [
            offset,
            *(
                i
                for i in range(offset + 1, end)
                if marks[i] != marks[i - 1] or i in arc_boundaries
            ),
            end,
        ]
        for left, right in zip(boundaries, boundaries[1:]):
            node = deepcopy(original._r)
            original._r.addprevious(node)
            run = Run(node, paragraph)
            run.text = text[left:right]
            mark = marks[left]
            if mark.color:
                color = _gray(mark.color) if settings.grayscale else mark.color
                apply_generated_color(run, color, next(bookmark_ids))
            if mark.style:
                _add_style(document, run, mark.sound, mark.style)
            if left in arcs:
                starts[left] = run
            if right in arc_ends:
                ends[right] = run
        original._r.getparent().remove(original._r)
        offset = end

    for left, syllable in arcs.items():
        first = starts.get(left)
        right = left + len(syllable)
        last = ends.get(right)
        if (
            first is None
            or last is None
            or any(start < right and end > left for start, end in protected_ranges)
        ):
            continue
        paragraph.paragraph_format.line_spacing = max(settings.line_spacing, 1.25)
        color = _gray(aids.arc_color) if settings.grayscale else aids.arc_color
        mark_arc(first, last, next(bookmark_ids), color)


def apply_reading_aids(document, paragraphs, settings, uses_script):
    aids = settings.reading_aids
    if aids is None or (
        aids.color_mode == "off"
        and not (aids.arcs or aids.silent_color or aids.phonemes)
    ):
        return
    needs_analyzer = _needs_analyzer(aids)
    groups = []
    words = {}
    protected_exercise = False
    for paragraph in paragraphs:
        text = paragraph.text
        if paragraph.style.name == "Exercice" or paragraph.style.name.startswith(
            ("Heading", "Titre", "Rubrique")
        ):
            protected_exercise = False
            continue
        if _EXERCISE.match(text):
            protected_exercise = bool(
                _PROTECTED.search(text) or _SOUND_EXERCISE.search(text)
            )
            if protected_exercise:
                continue
        if protected_exercise or _PROTECTED.search(text):
            continue
        first_word = 0
        for group in _groups(paragraph):
            fragments = groupby(
                group,
                key=lambda run: (
                    settings.preserve_script and uses_script(run, paragraph)
                ),
            )
            for script, runs in fragments:
                runs = list(runs)
                if script:
                    continue
                text = "".join(run.text for run in runs)
                groups.append((runs, text, first_word))
                for match in _word_matches(text):
                    first_word += 1
                    if needs_analyzer and _anchorable(match[0]):
                        words[match[0]] = None
    entries = analyze_batch(list(words)) if words else {}
    rules = {rule.sound: rule for rule in aids.phonemes}
    bookmark_ids = arc_bookmark_ids(document)
    for group, text, first_word in groups:
        _apply_group(
            document, group, text, settings, entries, rules, first_word, bookmark_ids
        )
