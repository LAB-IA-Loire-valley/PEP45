import logging
from time import sleep, time

from sqlalchemy.exc import OperationalError

from src.adapters.database import build_engine
from src.adapters.job_files import JobFiles
from src.adapters.jobs import JobQueue
from src.adapters.ocr import recognize_pdf_page
from src.adapters.pdf_text import extract_pdf_pages
from src.adapters.word import DocumentTooLarge, InvalidDocument, WordFormatter
from src.domain.jobs import SourceFormat
from src.domain.ocr import OcrError

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300
POLL_INTERVAL = 1


def process_next_job(
    queue: JobQueue, files: JobFiles, *, now: float | None = None
) -> bool:
    claim = queue.claim(now=time() if now is None else now, lease_seconds=LEASE_SECONDS)
    if claim is None:
        return False

    try:
        source = files.source_path(claim.id, claim.source_format).read_bytes()
        formatter = WordFormatter()
        if claim.source_format is SourceFormat.PDF:
            output = formatter.format_text_pages(
                extract_pdf_pages(
                    source,
                    selected_pages=claim.selected_pages,
                    recognize=recognize_pdf_page,
                ),
                claim.profile,
            )
        else:
            output = formatter.format(source, claim.profile)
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
    try:
        while True:
            try:
                if process_next_job(queue, files):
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
