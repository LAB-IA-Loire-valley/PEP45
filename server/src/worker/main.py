import logging
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Event, Thread
from time import monotonic, sleep, time

from sqlalchemy.exc import OperationalError

from src.adapters.database import build_engine
from src.adapters.job_files import JobFiles
from src.adapters.jobs import JobQueue
from src.adapters.ocr import open_pdf_ocr
from src.adapters.ollama_vision import DEFAULT_QWEN_MODEL, OllamaPageReviewer
from src.adapters.pdf_text import iter_pdf_pages
from src.adapters.word import DocumentTooLarge, InvalidDocument, WordFormatter
from src.domain.jobs import Claim, SourceFormat
from src.domain.ocr import OcrError, PageReview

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
) -> bool:
    started_at = time() if now is None else now
    started_elapsed = monotonic()

    def clock() -> float:
        return started_at + (monotonic() - started_elapsed)

    claim = queue.claim(now=started_at, lease_seconds=LEASE_SECONDS)
    if claim is None:
        return False

    with _keep_lease(queue, claim, clock):
        try:
            source = files.source_path(claim.id, claim.source_format)
            formatter = WordFormatter()
            if claim.source_format is SourceFormat.PDF:
                with (
                    source.open("rb") as stream,
                    open_pdf_ocr(source, review_page=review_pdf_page) as recognize,
                ):
                    pages = iter_pdf_pages(
                        stream, selected_pages=claim.selected_pages, recognize=recognize
                    )
                    output = formatter.format_text_pages(pages, claim.profile)
            else:
                output = formatter.format(source.read_bytes(), claim.profile)
            files.write_result(claim.id, claim.claim_id, output)
        except (InvalidDocument, DocumentTooLarge, OcrError) as error:
            queue.finish(claim, error=str(error))
        except Exception as error:
            logger.error("Adaptation %s : %s", claim.id, type(error).__name__)
            queue.finish(claim, error="Impossible de produire le document adapté.")
        else:
            if not queue.finish(claim, error=None):
                files.result_path(claim.id, claim.claim_id).unlink(missing_ok=True)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = build_engine()
    queue = JobQueue(engine)
    files = JobFiles()
    model = os.getenv("PEP45_QWEN_MODEL", DEFAULT_QWEN_MODEL).strip()
    review_pdf_page = OllamaPageReviewer(model) if model else None
    try:
        while True:
            try:
                if process_next_job(queue, files, review_pdf_page=review_pdf_page):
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
