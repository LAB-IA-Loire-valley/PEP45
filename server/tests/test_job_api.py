from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient
from pdf_samples import build_pdf
from sqlalchemy import delete

from src.adapters.database import build_engine
from src.adapters.jobs import jobs
from src.api.main import create_app
from src.worker.main import process_next_job


@pytest.fixture
def job_app(database_url, tmp_path):
    yield create_app(database_url=database_url, storage_dir=tmp_path)
    engine = build_engine(database_url)
    with engine.begin() as connection:
        connection.execute(delete(jobs))
    engine.dispose()


def _docx() -> bytes:
    document = Document()
    document.add_paragraph("Complète : ______")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def test_job_api_queues_tracks_and_downloads_a_docx(job_app, profile_settings):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id},
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 202
        url = response.headers["Location"]
        assert client.get(url).json()["status"] == "queued"
        assert client.get(f"{url}/result").status_code == 409

        assert (
            client.put(
                f"/profiles/{profile_id}", json={**profile_settings, "font_size": 30}
            ).status_code
            == 200
        )
        assert client.delete(f"/profiles/{profile_id}").status_code == 204
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)

        job = client.get(url).json()
        assert job["status"] == "succeeded"
        assert job["attempts"] == 1
        download = client.get(job["result_url"])
        assert download.status_code == 200
        assert "attachment" in download.headers["Content-Disposition"]
        paragraph = Document(BytesIO(download.content)).paragraphs[0]
        assert paragraph.text == "Complète : ______"
        assert paragraph.runs[0].font.size.pt == profile_settings["font_size"]


def test_job_api_returns_404_for_an_unknown_job(job_app):
    url = f"/adaptations/jobs/{uuid4()}"
    with TestClient(job_app) as client:
        assert client.get(url).status_code == 404
        assert client.get(f"{url}/result").status_code == 404


def test_two_uploads_create_independent_jobs(job_app, profile_settings):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        urls = [
            client.post(
                "/adaptations/jobs",
                data={"profile_id": profile_id},
                files={"document": ("test.docx", _docx())},
            ).headers["Location"]
            for _ in range(2)
        ]
        assert len(set(urls)) == 2
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        statuses = sorted(client.get(url).json()["status"] for url in urls)
        assert statuses == ["queued", "succeeded"]
        assert client.get(f"/profiles/{profile_id}").status_code == 200
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "source,expected_status",
    [
        (b"BT /F1 14 Tf 50 350 Td (Complete : _____) Tj ET", "succeeded"),
        (b"BT /F1 14 Tf (Titre) Tj ET 10 10 m 30 30 l S", "failed"),
    ],
)
def test_job_api_handles_simple_and_visual_pdfs(
    job_app, profile_settings, source, expected_status
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id},
            files={"document": ("test.pdf", build_pdf(source))},
        )
        assert response.status_code == 202
        url = response.headers["Location"]
        assert client.get(url).json()["source_format"] == "pdf"
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)

        job = client.get(url).json()
        assert job["status"] == expected_status
        if expected_status == "succeeded":
            result = client.get(job["result_url"])
            assert result.status_code == 200
            doc = Document(BytesIO(result.content))
            assert doc.paragraphs[0].text == "Complete : _____"
            assert (
                doc.paragraphs[0].runs[0].font.size.pt == profile_settings["font_size"]
            )
        else:
            assert job["result_url"] is None
            assert "éléments visuels" in job["error"]
        client.delete(f"/profiles/{profile_id}")
