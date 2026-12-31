from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from uuid import uuid4

import pytest
from docx import Document
from sqlalchemy import delete

from src.adapters.storage.database import build_engine
from src.adapters.storage.job_files import JobFiles
from src.adapters.storage.jobs import JobQueue, jobs
from src.domain.jobs import JobStatus
from src.domain.profiles import Profile
from src.worker import main as worker
from src.worker.main import process_next_job


@pytest.fixture
def worker_state(database_url, tmp_path):
    engine = build_engine(database_url)
    yield JobQueue(engine), JobFiles(tmp_path)
    with engine.begin() as connection:
        connection.execute(delete(jobs))
    engine.dispose()


def test_worker_uses_the_saved_profile_and_publishes_a_word_result(
    worker_state, profile_settings
):
    queue, files = worker_state
    job_id = uuid4()
    document = Document()
    document.add_paragraph("Complète : ______")
    source = BytesIO()
    document.save(source)
    files.write_source(job_id, source.getvalue())
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=100)

    assert process_next_job(queue, files, now=101)
    job = queue.get(job_id)
    assert job is not None and job.status is JobStatus.SUCCEEDED
    assert job.claim_id is not None
    adapted = Document(files.result_path(job_id, job.claim_id))
    assert adapted.paragraphs[0].text == "Complète : ______"
    assert adapted.paragraphs[0].runs[0].font.size.pt == profile_settings["font_size"]
    assert not process_next_job(queue, files, now=102)


def test_worker_reports_a_corrupt_docx_without_exposing_a_file_path(
    worker_state, profile_settings
):
    queue, files = worker_state
    job_id = uuid4()
    files.write_source(job_id, b"not a docx")
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=100)

    assert process_next_job(queue, files, now=101)
    job = queue.get(job_id)
    assert job is not None and job.status is JobStatus.FAILED
    assert job.error == "Le contenu n’est pas un document DOCX lisible."


def test_worker_renews_a_job_while_the_document_is_processing(
    worker_state, profile_settings, monkeypatch
):
    queue, files = worker_state
    job_id = uuid4()
    files.write_source(job_id, b"example")
    queue.enqueue(job_id, Profile(id=uuid4(), **profile_settings), now=100)
    formatting_started = Event()
    lease_renewed = Event()
    release_formatter = Event()
    elapsed = 0.0
    renew = queue.renew

    def format_document(*_):
        formatting_started.set()
        assert release_formatter.wait(3)
        return b"adapted"

    def record_renewal(claim, *, now, lease_seconds):
        renewed = renew(claim, now=now, lease_seconds=lease_seconds)
        if now >= 104 and renewed:
            lease_renewed.set()
        return renewed

    monkeypatch.setattr(worker.WordFormatter, "format", format_document)
    monkeypatch.setattr(worker, "LEASE_SECONDS", 5)
    monkeypatch.setattr(worker, "LEASE_RENEW_INTERVAL", 0.02)
    monkeypatch.setattr(worker, "monotonic", lambda: elapsed)
    monkeypatch.setattr(queue, "renew", record_renewal)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(process_next_job, queue, files, now=100)
        try:
            assert formatting_started.wait(2)
            elapsed = 4
            assert lease_renewed.wait(2)
            assert queue.claim(now=105, lease_seconds=5) is None
        finally:
            release_formatter.set()
        assert result.result(timeout=3)
    job = queue.get(job_id)
    assert job is not None and job.status is JobStatus.SUCCEEDED
    assert job.attempts == 1
