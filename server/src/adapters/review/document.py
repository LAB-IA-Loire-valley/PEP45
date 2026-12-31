"""Versioned review of generated PDF adaptations, isolated by job and claim."""

import json
import logging
import re
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import uuid4

from docx import Document
from pydantic import TypeAdapter
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdfium2 import PdfDocument

from src.adapters.pdf.pdf_line_marking import mark_rendered_lines
from src.adapters.pdf.pdf_reading_arcs import draw_reading_arcs
from src.adapters.pdf.pdf_tables import check_table_render, document_for_table_review
from src.adapters.pdf.pdf_workspaces import check_workspaces
from src.adapters.reading.fonts import resolve_font
from src.adapters.reading.reading_aids import unresolved_words
from src.adapters.reading.source_reading import (
    REVIEW_SOURCE_INK,
    REVIEW_SOURCE_SCRIPT,
    corrected_word,
)
from src.adapters.storage.job_files import JobFiles
from src.adapters.word.formatter import InvalidDocument, WordFormatter
from src.adapters.word.word_arcs import document_for_arc_render
from src.adapters.word.word_emphasis import REVIEW_EMPHASIS
from src.adapters.word.word_exercises import (
    allow_question_breaks,
    clear_planned_breaks,
    excess_exercises,
    move_exercises_to_next_sheet,
    read_marks,
    rendered_units,
)
from src.adapters.word.word_pagination import rendered_source_pages, source_page_numbers
from src.adapters.word.word_reading_ink import document_for_line_ink
from src.domain.ocr import OcrPage, OcrParagraph, OcrWord, SourceFigure
from src.domain.profiles import Profile
from src.domain.reading import LineMarking

logger = logging.getLogger(__name__)
PAGE = TypeAdapter(OcrPage)
PDF_LOCK = Lock()
PAGINATION_RETRIES = 2
MISSING_EXERCISE_MARKS = (
    "Contrôle de la pagination indisponible pour certains exercices. "
    "Signets de position manquants dans le PDF."
)
RENDER_RETRY_ERRORS = (OSError, ValueError, PdfReadError, subprocess.SubprocessError)


def split_exercise(text, rendered):
    def compact(value):
        return "".join(value.casefold().split())

    expected = compact(text)
    parts = [compact(part) for part in rendered]
    return (
        bool(expected)
        and not any(expected in part for part in parts)
        and expected in "".join(parts)
    )


def _convert_word(
    path,
    work,
    converter,
    *,
    arcs,
    inspect_tables,
    named_marks,
    protect_ink,
    preserve_source,
):
    work.mkdir()
    document, markers = document_for_arc_render(path) if arcs else (None, {})
    words = ()
    warning = ""
    if inspect_tables:
        table_document, words, incomplete = document_for_table_review(
            BytesIO(document) if document is not None else path
        )
        document = table_document or document
        if incomplete:
            warning = "Certaines cellules demandent un contrôle visuel."
    if protect_ink:
        guarded = document_for_line_ink(
            BytesIO(document) if document is not None else path, preserve_source
        )
        if guarded is not None:
            document = guarded
            named_marks = True
    source = path
    if document is not None:
        source = work / "apercu.docx"
        source.write_bytes(document)
    subprocess.run(
        [
            converter,
            "-env:UserInstallation=" + (work / "office").as_uri(),
            "--headless",
            "--convert-to",
            'pdf:writer_pdf_Export:{"ExportBookmarksToPDFDestination":{"type":"boolean","value":"true"}}'
            if words or named_marks
            else "pdf",
            "--outdir",
            str(work),
            str(source),
        ],
        check=True,
        timeout=180,
        capture_output=True,
    )
    return work / source.with_suffix(".pdf").name, markers, words, warning


def _exercise_alerts(exercises, units, alerts):
    for exercise in exercises:
        issues = alerts.setdefault(exercise.source, [])
        name = f"Exercice {exercise.label}"
        if any(
            start not in units or end not in units for start, end in exercise.segments
        ):
            issue = MISSING_EXERCISE_MARKS
        elif any(units[start] != units[end] for start, end in exercise.segments):
            issue = f"{name} · un bloc de l’exercice déborde. Vérifier la coupure ou choisir un format plus grand."
        else:
            continue
        if issue not in issues:
            issues.append(issue)


def _render_exercises(
    path, work, document, exercises, convert, *, double_a5, maximum, alerts
):
    """Keep the conservative Word until a rendered variant is available."""
    variant = None
    optimized = maximum is not None and clear_planned_breaks(document)
    if optimized:
        candidate = work / "exercices-fluides.docx"
        document.save(candidate)
        try:
            result = convert(candidate, "natural")
            variant = candidate
        except RENDER_RETRY_ERRORS as error:
            logger.warning(
                "Pagination sans sauts préparés indisponible (%s).",
                type(error).__name__,
            )
            document = Document(path)
    if variant is None:
        result = convert(path, "initial")
    units = rendered_units(result[0], double_a5=double_a5)
    work_issues = check_workspaces(result[0], document, double_a5=double_a5)
    opened = set()
    moved = set()
    for attempt in range(PAGINATION_RETRIES):
        split = tuple(
            e
            for e in exercises
            if e.beginning not in opened
            and len(e.segments) > 1
            and e.beginning in units
            and e.segments[-1][1] in units
            and units[e.beginning] != units[e.segments[-1][1]]
        )
        excess = (
            tuple(
                e
                for e in excess_exercises(exercises, units, maximum)
                if e.beginning not in moved
            )
            if maximum is not None
            else ()
        )
        movable = {(issue.source, issue.label) for issue in work_issues if issue.move}
        displaced = tuple(
            e
            for e in exercises
            if (e.source, e.label) in movable
            and e.beginning not in moved
            and e.beginning in units
            and len(e.segments) == 1
        )
        if not (split or excess or displaced):
            break
        allow_question_breaks(document, split)
        move_exercises_to_next_sheet(document, (*excess, *displaced))
        opened.update(e.beginning for e in split)
        moved.update(e.beginning for e in (*excess, *displaced))
        candidate = work / f"pagination-{attempt}.docx"
        document.save(candidate)
        try:
            adjusted = convert(candidate, f"adjusted-{attempt}")
            adjusted_units = rendered_units(adjusted[0], double_a5=double_a5)
        except RENDER_RETRY_ERRORS as error:
            logger.warning(
                "Recomposition des exercices indisponible (%s).", type(error).__name__
            )
            break
        result, units, variant = adjusted, adjusted_units, candidate
        work_issues = check_workspaces(result[0], document, double_a5=double_a5)

    if maximum is not None:
        excess = excess_exercises(exercises, units, maximum)
        missing = tuple(e for e in exercises if e.beginning not in units)
        if (excess or missing) and optimized and variant is not None:
            conservative = Document(path)
            allow_question_breaks(
                conservative, tuple(e for e in exercises if e.beginning in opened)
            )
            candidate = work / "pagination-conservative.docx"
            conservative.save(candidate)
            try:
                fallback = convert(candidate, "conservative")
                fallback_units = rendered_units(fallback[0], double_a5=double_a5)
            except RENDER_RETRY_ERRORS as error:
                logger.warning(
                    "Pagination avec sauts préparés indisponible (%s).",
                    type(error).__name__,
                )
            else:
                result, units, variant = fallback, fallback_units, candidate
                work_issues = check_workspaces(
                    result[0], conservative, double_a5=double_a5
                )
                excess = excess_exercises(exercises, units, maximum)
                missing = tuple(e for e in exercises if e.beginning not in units)
        for source in {e.source for e in excess}:
            alerts.setdefault(source, []).append(
                f"Vérifier le plafond de {maximum} exercices par feuille."
            )

    _exercise_alerts(exercises, units, alerts)
    for issue in work_issues:
        message = f"Exercice {issue.label} · {issue.message}"
        if message not in alerts.setdefault(issue.source, []):
            alerts[issue.source].append(message)
    return result, variant


def render_document(
    path: Path,
    font: str | None,
    *,
    arcs: bool = False,
    lines: LineMarking | None = None,
    double_a5: bool = False,
    grayscale: bool = False,
    table_alerts: dict[int, list[str]] | None = None,
    exercise_alerts: dict[int, list[str]] | None = None,
    source_pages: dict[int, list[int]] | None = None,
    max_exercises: int | None = None,
    preserve_source: bool = False,
):
    converter = shutil.which("libreoffice")
    if not converter:
        return [], "Aperçu indisponible. Vérifier la pagination dans Word."
    try:
        with TemporaryDirectory() as folder:
            work = Path(folder)
            document = (
                Document(path)
                if exercise_alerts is not None or source_pages is not None
                else None
            )
            exercises = read_marks(document) if exercise_alerts is not None else ()
            sources = source_page_numbers(document) if source_pages is not None else ()

            def convert(source, name):
                return _convert_word(
                    source,
                    work / name,
                    converter,
                    arcs=arcs,
                    inspect_tables=table_alerts is not None,
                    named_marks=bool(exercises or sources),
                    protect_ink=bool(lines and lines.mode == "color"),
                    preserve_source=preserve_source,
                )

            if exercises:
                result, variant = _render_exercises(
                    path,
                    work,
                    document,
                    exercises,
                    convert,
                    double_a5=double_a5,
                    maximum=max_exercises,
                    alerts=exercise_alerts,
                )
            else:
                result, variant = convert(path, "initial"), None
            rendered, markers, words, warning = result
            if sources:
                source_pages.update(rendered_source_pages(rendered, sources))
            if words and table_alerts is not None:
                try:
                    table_alerts.update(check_table_render(rendered, words))
                except Exception as error:
                    logger.warning(
                        "Contrôle des tableaux indisponible (%s).", type(error).__name__
                    )
                    table_alerts[0] = [
                        "Contrôle automatique des tableaux indisponible."
                    ]
                warning = " ".join(filter(None, (warning, *table_alerts.pop(0, ()))))
            if markers:
                illustrated = work / "adaptation-arcs.pdf"
                _, positioned = draw_reading_arcs(rendered, illustrated, markers)
                rendered = illustrated
                if positioned != len(markers):
                    warning = " ".join(
                        filter(
                            None,
                            (warning, "Certains arcs sont à vérifier dans le PDF."),
                        )
                    )
            if lines:
                marked = work / "lignes-reperees.pdf"
                with PDF_LOCK:
                    mark_rendered_lines(
                        rendered,
                        marked,
                        lines,
                        double_a5=double_a5,
                        grayscale=grayscale,
                    )
                rendered = marked
            with PdfReader(rendered) as pdf:
                pages = [p.extract_text() for p in pdf.pages]
            JobFiles._write(path.with_suffix(".pdf"), rendered.read_bytes())
            if variant is not None:
                JobFiles._write(path, variant.read_bytes())
        match = resolve_font(font) if font else None
        if match and not match.exact:
            message = (
                f"Aperçu en {match.family}. Vérifier la pagination en {font} dans Word."
            )
            warning = " ".join(filter(None, (warning, message)))
        return pages, warning
    except Exception as error:
        logger.warning("Rendu du Word indisponible (%s).", type(error).__name__)
        return [], "Rendu indisponible. Vérifier la pagination dans Word."


def pdf_page_count(path: Path) -> int:
    with PDF_LOCK, PdfDocument(path) as pdf:
        return len(pdf)


def image_of(path: Path, number: int, *, size: int = 1500) -> bytes:
    with PDF_LOCK, PdfDocument(path) as pdf:
        if not 1 <= number <= len(pdf):
            raise IndexError("Page indisponible")
        page = pdf[number - 1]
        try:
            bitmap = page.render(scale=size / max(page.get_size()))
            try:
                output = BytesIO()
                bitmap.to_pil().save(output, "PNG")
                return output.getvalue()
            finally:
                bitmap.close()
        finally:
            page.close()


def _correct_paragraph(block, text):
    if not block.writing_grids:
        word, dropped = corrected_word(block.words, text)
        return (word,), dropped
    # Keep the original picture and its coordinates on both sides of each edit.
    fragments = text.split("________")
    if len(fragments) != len(block.writing_grids) + 1:
        raise InvalidDocument(
            "Conservez les repères ________ de chaque grille d’écriture."
        )
    result = []
    original = []
    dropped = False
    for word in (*block.words, None):
        if word is not None and not word.writing_grid:
            original.append(word)
            continue
        fragment = fragments.pop(0).strip()
        if fragment:
            corrected, lost = corrected_word(original or [OcrWord("", False)], fragment)
            result.append(corrected)
            dropped |= lost
        elif original:
            dropped |= any(w.source_spans for w in original)
        if word is not None:
            result.append(word)
        original.clear()
    return tuple(result), dropped


class Review:
    def __init__(self, result: Path):
        self.original = result
        self.root = result.with_suffix(".review")
        self.index = self.root / "current.json"

    def state(self):
        if self.index.is_file():
            return json.loads(self.index.read_bytes())
        return None

    def store_page(self, number, page):
        if not isinstance(page, OcrPage):
            page = OcrPage(number, tuple((OcrWord(line, False),) for line in page))
        # Persist only one copy of each figure and text block.
        if page.paragraphs is not None:
            page = replace(page, lines=(), figures=())
        JobFiles._write(self.root / f"{number}.json", PAGE.dump_json(page))
        return page

    def read_page(self, state, number):
        page = PAGE.validate_json((self.root / f"{number}.json").read_bytes())
        edits = state["changes"].get(str(number), {})
        if not edits:
            return page
        blocks = list(page.paragraphs or (OcrParagraph(row) for row in page.lines))
        alerts = list(page.alerts)
        for index, text in edits.items():
            block = blocks[int(index)]
            words, dropped = _correct_paragraph(block, text)
            blocks[int(index)] = replace(block, words=words)
            if dropped:
                alerts.append(REVIEW_SOURCE_INK)
        page = replace(page, alerts=tuple(dict.fromkeys(alerts)))
        if page.paragraphs is None:
            return replace(page, lines=tuple(p.words for p in blocks))
        return replace(page, paragraphs=tuple(blocks))

    @contextmanager
    def lock(self):
        import fcntl

        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.root / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def profile(self, state, profile: Profile) -> Profile:
        return Profile.model_validate(
            {
                **profile.model_dump(),
                **state.get("settings", {}),
                "transcriber_note": state.get(
                    "transcriber_note", profile.transcriber_note
                ),
            }
        )

    def view(self, state, number, profile: Profile | None = None):
        page = self.read_page(state, number)
        blocks = page.paragraphs or tuple(OcrParagraph(row) for row in page.lines)
        entries = []
        for i, block in enumerate(blocks):
            if isinstance(block, OcrParagraph) and block.words:
                entries.append(
                    {
                        "index": i,
                        "text": " ".join(w.text for w in block.words),
                        "role": block.role,
                    }
                )
            elif isinstance(block, SourceFigure):
                entries.append({"index": i, "role": block.kind})
            else:
                entries.append({"index": i, "role": "table"})
        mapped = state["mapping"]
        alerts = state["alerts"]
        labels = state.get("labels", {})
        summaries = [
            {
                "number": n,
                "label": labels.get(str(n)),
                "needs_review": bool(alerts.get(str(n))),
                "output_pages": mapped.get(str(n), []),
            }
            for n in state["pages"]
        ]
        values = (
            self.profile(state, profile).model_dump(exclude={"id", "author", "name"})
            if profile
            else None
        )
        return {
            key: state[key] for key in ("revision", "pages", "validated", "warning")
        } | {
            "number": number,
            "label": page.source_label,
            "blocks": entries,
            "alerts": state["alerts"].get(str(number), []),
            "preview": state["preview"],
            "transcriber_note": state.get("transcriber_note"),
            "final_pdf_available": self.final_pdf(state) is not None,
            "output_pages": mapped.get(str(number), []),
            "page_index": summaries,
            "settings": values,
            "profile_name": profile.name if profile else None,
        }

    def publish(self, state):
        state["revision"] = uuid4().hex
        JobFiles._write(self.index, json.dumps(state, ensure_ascii=False).encode())

    def result(self, state):
        if not state or not state["file"]:
            return self.original
        return self.root / state["file"]

    def final_pdf(self, state):
        if not state:
            return None
        if "final_file" in state:
            path = self.result({"file": state["final_file"]}).with_suffix(".pdf")
        elif state["pages"] and set(state["validated"]) == set(state["pages"]):
            path = self.result(state).with_suffix(".pdf")
        else:
            return None
        return path if path.is_file() else None

    def inspect(self, state, profile):
        aids = profile.reading_aids
        table_alerts: dict[int, list[str]] = {}
        exercise_alerts: dict[int, list[str]] = {}
        source_pages: dict[int, list[int]] = {}
        rendered, warning = render_document(
            self.result(state),
            profile.font,
            arcs=bool(aids and aids.arcs),
            lines=aids.lines if aids else None,
            double_a5=profile.page_layout == "double_a5",
            grayscale=profile.grayscale,
            exercise_alerts=exercise_alerts,
            source_pages=source_pages,
            max_exercises=profile.max_exercises_per_page,
            preserve_source=bool(aids and aids.preserve_source),
            **({"table_alerts": table_alerts} if profile.fit_tables else {}),
        )
        state.update(
            warning=warning, preview=len(rendered), alerts={}, mapping={}, labels={}
        )
        for n in state["pages"]:
            page = self.read_page(state, n)
            issues = [
                alert
                for alert in page.alerts
                if alert != REVIEW_SOURCE_INK or aids and aids.preserve_source
            ]
            if page.needs_layout_review and not issues:
                issues.append("Vérifier la disposition des blocs et les consignes.")
            if n in state.get("emphasis_reviews", ()):
                issues.append(REVIEW_EMPHASIS)
            issues.extend(state.get("format_alerts", {}).get(str(n), ()))
            issues.extend(exercise_alerts.get(n, ()))
            if (
                profile.max_exercises_per_page is not None
                and page.needs_layout_review
                and n not in exercise_alerts
            ):
                issues.append(
                    "Vérifier les débuts d’exercices et le plafond par feuille."
                )
            blocks = page.paragraphs or tuple(OcrParagraph(row) for row in page.lines)
            if any(
                w.uncertain
                for b in blocks
                if isinstance(b, OcrParagraph)
                for w in b.words
            ):
                issues.append("Relire les mots surlignés.")
            text_blocks = [
                " ".join(w.text for w in b.words)
                for b in blocks
                if isinstance(b, OcrParagraph)
            ]
            if profile.preserve_script:
                if page.raster_text:
                    issues.append(REVIEW_SOURCE_SCRIPT)
                script = {
                    span.family
                    for b in blocks
                    if isinstance(b, OcrParagraph)
                    for w in b.words
                    for span in w.source_spans
                    if span.family
                }
                for family in sorted(script):
                    match = resolve_font(family)
                    if not match or not match.exact:
                        issues.append(
                            f"Écriture script · police « {family} » à vérifier dans le rendu."
                        )
            if aids:
                sample = " ".join(text_blocks)
                for index, block in enumerate(blocks, 1):
                    if not isinstance(block, OcrParagraph):
                        continue
                    unresolved = unresolved_words(
                        " ".join(w.text for w in block.words), aids
                    )
                    if unresolved:
                        issues.append(
                            f"Aides à la lecture · bloc {index}, vérifier « "
                            + " », « ".join(unresolved[:5])
                            + " »."
                        )
                if (
                    aids.preserve_source
                    and re.search(
                        r"\ben (?:rouge|vert|bleu|jaune|orange|violet|rose|gris)\b",
                        sample,
                        re.I,
                    )
                    and not any(
                        w.source_spans or w.color
                        for b in blocks
                        if isinstance(b, OcrParagraph)
                        for w in b.words
                    )
                ):
                    issues.append(
                        "Aides à la lecture · comparer le codage couleur avec le PDF d’origine."
                    )
            if page.source_label:
                state["labels"][str(n)] = page.source_label
            matches = source_pages.get(n, [])
            if matches:
                state["mapping"][str(n)] = matches
            elif rendered:
                issues.append(
                    "Correspondance avec les feuilles adaptées indisponible. "
                    "Signets de pagination manquants ou invalides dans le PDF."
                )
            for output_page in state["mapping"].get(str(n), ()):
                issues.extend(table_alerts.get(output_page, ()))
            for i, exercise in enumerate(page.exercises, 1):
                group = blocks[exercise.start : exercise.end]
                text = " ".join(
                    w.text
                    for b in group
                    if isinstance(b, OcrParagraph) and b.label != "WritingLine"
                    for w in b.words
                )
                name = f"Exercice {exercise.number or i}"
                if re.search(r"\bcoche\b", text, re.I) and not re.search("[☐☒]", text):
                    issues.append(f"{name} · vérifier la présence des cases.")
                if re.search(r"\b(trace|reproduis|relie)\b", text, re.I) and not any(
                    isinstance(b, SourceFigure) for b in group
                ):
                    issues.append(f"{name} · vérifier le support de l’exercice.")
                if matches and n not in exercise_alerts:
                    parts = [rendered[m - 1] for m in matches]
                    body = [
                        re.sub(
                            r"(?:Manuel|Source PDF)\s*\d+\s*•\s*Adaptation\s*\d+", "", t
                        )
                        for t in parts
                    ]
                    if split_exercise(text, body):
                        issues.append(
                            f"{name} · le texte se poursuit sur une autre page."
                        )
            if issues:
                state["alerts"][str(n)] = list(dict.fromkeys(issues))

    def start(self, pages, profile, *, format_alerts):
        state = dict(
            pages=pages,
            changes={},
            validated=[],
            file=None,
            transcriber_note=profile.transcriber_note,
            format_alerts=format_alerts,
        )
        self.inspect(state, profile)
        self.publish(state)
        return tuple(map(int, state["alerts"]))

    def update(
        self,
        state,
        number,
        edits,
        validate,
        profile,
        *,
        note_changed=False,
        settings_changed=False,
    ):
        if "final_file" not in state and self.final_pdf(state):
            state["final_file"] = state["file"]
        if edits or note_changed or settings_changed:
            if edits:
                state["changes"].setdefault(str(number), {}).update(edits)
            state["file"] = uuid4().hex + ".docx"
            pages = (self.read_page(state, n) for n in state["pages"])
            effective = self.profile(state, profile)
            format_alerts = {}

            def report_review(number, message):
                format_alerts.setdefault(str(number), []).append(message)

            output = WordFormatter().format_text_pages(
                pages, effective, on_review=report_review
            )
            state.pop("emphasis_reviews", None)
            state["format_alerts"] = format_alerts
            path = self.result(state)
            JobFiles._write(path, output)
            self.inspect(state, effective)
            if settings_changed and not state["preview"]:
                path.unlink(missing_ok=True)
                path.with_suffix(".pdf").unlink(missing_ok=True)
                raise InvalidDocument(
                    "Le rendu des nouveaux réglages a échoué. Les réglages précédents sont disponibles dans l’éditeur."
                )
        validated = (
            set() if note_changed or settings_changed else set(state["validated"])
        )
        if validate:
            validated.add(number)
        else:
            validated.discard(number)
        state["validated"] = sorted(validated)
        if (
            validated == set(state["pages"])
            and self.result(state).with_suffix(".pdf").is_file()
        ):
            state["final_file"] = state["file"]
        self.publish(state)
