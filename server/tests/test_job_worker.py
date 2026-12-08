from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from sqlalchemy import delete

from src.adapters.database import build_engine
from src.adapters.job_files import JobFiles
from src.adapters.jobs import JobQueue, jobs
from src.domain.jobs import JobStatus
from src.domain.profiles import Profile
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
