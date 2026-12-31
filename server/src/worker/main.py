import logging
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from threading import Event, Thread
from time import monotonic, sleep, time

from sqlalchemy.exc import OperationalError

from src.adapters.ai.ollama_text import OllamaInstructionAdapter
from src.adapters.ai.ollama_vision import (
    DEFAULT_IMAGE_EDGE,
    DEFAULT_QWEN_MODEL,
    OllamaPageReviewer,
    _generate,
)
from src.adapters.ai.surya_reader import SuryaPageReader
from src.adapters.dtbook.dtbook_adaptation import FigureReviewer, adapt_dtbook
from src.adapters.dtbook.reader import DtbookImage, read_dtbook
from src.adapters.exports.conversion import convert
from src.adapters.pdf.ocr import open_pdf_ocr
from src.adapters.pdf.pdf_text import iter_pdf_pages
from src.adapters.review.document import Review, render_document
from src.adapters.storage.database import build_engine
from src.adapters.storage.job_files import JobFiles
from src.adapters.storage.jobs import JobQueue
from src.adapters.word.formatter import DocumentTooLarge, InvalidDocument, WordFormatter
from src.domain.jobs import Claim, SourceFormat
from src.domain.ocr import OcrError, OcrPage, PageReview, RasterReader

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300
LEASE_RENEW_INTERVAL = 30
POLL_INTERVAL = 1


@contextmanager
def _keep_lease(
    queue: JobQueue, claim: Claim, clock: Callable[[], float]
) -> Iterator[None]:
    stop = Event()

    def renew() -> None:
        while not stop.wait(LEASE_RENEW_INTERVAL):
            try:
                if not queue.renew(claim, now=clock(), lease_seconds=LEASE_SECONDS):
                    return
            except OperationalError:
                logger.warning("Renouvellement de la tâche %s indisponible.", claim.id)

    heartbeat = Thread(target=renew, name="adaptation-lease")
    heartbeat.start()
    try:
        yield
    finally:
        stop.set()
        heartbeat.join()


def process_next_job(
    queue: JobQueue,
    files: JobFiles,
    *,
    now: float | None = None,
    review_pdf_page: PageReview | None = None,
    review_pdf_layout: PageReview | None = None,
    read_surya: RasterReader | None = None,
    adapt_pdf_text: Callable[[OcrPage], OcrPage] | None = None,
    review_pdf_spacing: Callable[[OcrPage], OcrPage] | None = None,
    review_dtbook_figure: FigureReviewer | None = None,
    read_dtbook_image: RasterReader | None = None,
) -> bool:
    started_at = time() if now is None else now
    started_elapsed = monotonic()

    def clock() -> float:
        return started_at + (monotonic() - started_elapsed)

    claim = queue.claim(now=started_at, lease_seconds=LEASE_SECONDS)
    if claim is None:
        return False

    counts = {}

    def progress(stage, page=None, **details):
        counts.update(details)
        files.write_progress(
            claim.id, claim.claim_id, stage, page, started_at=started_at, **counts
        )

    def start_page(number, completed, total):
        progress("extraction", number, completed_pages=completed, total_pages=total)

    def finish(*, error, review_pages=()):
        progress("finished", finished_at=clock())
        return queue.finish(claim, error=error, review_pages=review_pages)

    def traced(reader, stage):
        if reader is None:
            return None

        def run(image, page, *args):
            progress(stage, page.number if isinstance(page, OcrPage) else page)
            return reader(image, page, *args)

        return run

    progress("extraction")
    if claim.target is not None:
        with _keep_lease(queue, claim, clock):
            try:
                convert(
                    claim,
                    files,
                    progress,
                    on_page_start=start_page,
                    read_surya=traced(read_surya, "ocr"),
                    review_layout=traced(review_pdf_layout, "vision"),
                )
            except (InvalidDocument, DocumentTooLarge, OcrError) as error:
                finish(error=str(error)[:240])
            except Exception as error:
                logger.exception("Conversion %s : %s", claim.id, type(error).__name__)
                finish(error="Impossible de convertir ce document.")
            else:
                finish(error=None)
        return True
    review = Review(files.result_path(claim.id, claim.claim_id))
    processed = []
    review_pages: list[int] = []
    review_alerts: tuple[str, ...] = ()
    format_alerts: dict[str, list[str]] = {}
    simplify = claim.profile.simplify_instructions
    detect_emphasis = claim.profile.replaces_source_emphasis
    positioned = (
        simplify
        or detect_emphasis
        or claim.profile.preserve_script
        or bool(
            claim.profile.reading_aids and claim.profile.reading_aids.preserve_source
        )
        or claim.profile.fit_tables
        or claim.profile.table_border_width is not None
    )

    def report_review(number: int, message: str) -> None:
        format_alerts.setdefault(str(number), []).append(message)

    def track_pages(
        pages: Iterator[tuple[str, ...] | OcrPage],
    ) -> Iterator[tuple[str, ...] | OcrPage]:
        for ordinal, page in enumerate(pages, 1):
            number = (
                claim.selected_pages[ordinal - 1] if claim.selected_pages else ordinal
            )
            if isinstance(page, OcrPage):
                if any(
                    getattr(block, "spacing_hint", None)
                    for block in page.paragraphs or ()
                ):
                    if review_pdf_spacing is not None:
                        progress("language", page.number)
                        page = review_pdf_spacing(page)
                    else:
                        page = replace(
                            page,
                            needs_layout_review=True,
                            alerts=(
                                *page.alerts,
                                "Vérifier les espaces entre les mots.",
                            ),
                        )
                if simplify:
                    if adapt_pdf_text is not None and review_pdf_layout is not None:
                        progress("language", page.number)
                    page = (
                        adapt_pdf_text(page)
                        if adapt_pdf_text is not None and review_pdf_layout is not None
                        else replace(page, needs_layout_review=True)
                    )
                if page.needs_layout_review:
                    review_pages.append(page.number)
            progress("composition", number)
            processed.append(number)
            yield review.store_page(number, page)

    with _keep_lease(queue, claim, clock):
        try:
            source = files.source_path(claim.id, claim.source_format)
            formatter = WordFormatter()
            if claim.source_format is SourceFormat.PDF:

                def report_page(number, *, force_positioned=False):
                    return recognize(number, force_positioned=force_positioned)

                with (
                    source.open("rb") as stream,
                    open_pdf_ocr(
                        source,
                        review_page=traced(review_pdf_page, "vision"),
                        review_layout=traced(review_pdf_layout, "vision"),
                        read_surya=traced(read_surya, "ocr"),
                        positioned=positioned,
                        detect_emphasis=True,
                        report_stage=progress,
                    ) as recognize,
                ):
                    pages = iter_pdf_pages(
                        stream,
                        selected_pages=claim.selected_pages,
                        recognize=report_page,
                        recognize_emphasis=lambda number: report_page(
                            number, force_positioned=True
                        ),
                        positioned=positioned,
                        detect_columns=read_surya is not None,
                        include_source_labels=True,
                        on_page_start=start_page,
                    )
                    output = formatter.format_text_pages(
                        track_pages(pages),
                        claim.profile,
                        on_review=report_review,
                    )
            elif claim.source_format is SourceFormat.XML:
                images: list[DtbookImage] = []
                document = read_dtbook(source.read_bytes(), images=images)
                review_alerts = adapt_dtbook(
                    document,
                    images=images,
                    simplify=simplify,
                    read_surya=read_dtbook_image or read_surya,
                    review_figure=review_dtbook_figure,
                    adapt_text=adapt_pdf_text,
                    progress=progress,
                )
                output = formatter.format_document(document, claim.profile)
            else:
                output = formatter.format(source.read_bytes(), claim.profile)
            if processed:
                progress("composition", completed_pages=len(processed))
            else:
                progress("composition")
            files.write_result(claim.id, claim.claim_id, output)
            if processed:
                progress("preview")
                review_pages = list(
                    review.start(processed, claim.profile, format_alerts=format_alerts)
                )
            else:
                aids = claim.profile.reading_aids
                progress("preview")
                table_alerts: dict[int, list[str]] = {}
                exercise_alerts: dict[int, list[str]] = {}
                rendered, _ = render_document(
                    review.original,
                    claim.profile.font,
                    arcs=bool(aids and aids.arcs),
                    lines=aids.lines if aids else None,
                    double_a5=claim.profile.page_layout == "double_a5",
                    grayscale=claim.profile.grayscale,
                    **(
                        {"preserve_source": True}
                        if aids and aids.preserve_source
                        else {}
                    ),
                    **(
                        {"table_alerts": table_alerts}
                        if claim.profile.fit_tables
                        else {}
                    ),
                    **(
                        {
                            "exercise_alerts": exercise_alerts,
                            "max_exercises": claim.profile.max_exercises_per_page,
                        }
                        if claim.profile.max_exercises_per_page is not None
                        else {}
                    ),
                )
                review_pages = (
                    list(range(1, len(rendered) + 1))
                    if any(exercise_alerts.values())
                    else sorted(table_alerts)
                )
            if review_alerts:
                files.write_review_alerts(claim.id, claim.claim_id, review_alerts)
        except (InvalidDocument, DocumentTooLarge, OcrError) as error:
            finish(error=str(error))
        except Exception as error:
            logger.exception("Adaptation %s : %s", claim.id, type(error).__name__)
            finish(error="Impossible de produire le document adapté.")
        else:
            if not finish(error=None, review_pages=tuple(review_pages)):
                files.result_path(claim.id, claim.claim_id).unlink(missing_ok=True)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = build_engine()
    queue = JobQueue(engine)
    files = JobFiles()
    model = os.getenv("PEP45_QWEN_MODEL", DEFAULT_QWEN_MODEL).strip()
    text_model = os.getenv("PEP45_TEXT_MODEL", model).strip()
    adapt_pdf_text = (
        OllamaInstructionAdapter(text_model, _generate) if text_model else None
    )
    review_pdf_page = None
    if model:
        think_setting = os.getenv("PEP45_QWEN_THINK", "")
        if think_setting not in ("", "0", "1"):
            raise ValueError("PEP45_QWEN_THINK doit valoir 0, 1 ou rester vide.")
        image_edge = int(os.getenv("PEP45_QWEN_IMAGE_EDGE", str(DEFAULT_IMAGE_EDGE)))
        review_pdf_page = OllamaPageReviewer(
            model,
            think=None if not think_setting else think_setting == "1",
            image_edge=image_edge,
        )
    review_pdf_layout = review_pdf_page.classify_layout if review_pdf_page else None
    review_dtbook_figure = (
        review_pdf_page.review_dtbook_figure if review_pdf_page else None
    )
    surya_python = os.getenv("PEP45_SURYA_PYTHON", "").strip()
    read_surya = SuryaPageReader(surya_python) if surya_python else None
    try:
        while True:
            try:
                if process_next_job(
                    queue,
                    files,
                    review_pdf_page=review_pdf_page,
                    review_pdf_layout=review_pdf_layout,
                    read_surya=read_surya,
                    adapt_pdf_text=adapt_pdf_text,
                    review_pdf_spacing=adapt_pdf_text.resolve_spacing
                    if adapt_pdf_text
                    else None,
                    review_dtbook_figure=review_dtbook_figure,
                    read_dtbook_image=read_surya.read_figure if read_surya else None,
                ):
                    continue
            except OperationalError:
                logger.warning("Base indisponible, nouvelle tentative après une pause.")
            sleep(POLL_INTERVAL)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
