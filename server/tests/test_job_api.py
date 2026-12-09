import json
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from fastapi.testclient import TestClient
from ocr_samples import build_scan
from pdf_samples import build_pdf
from sqlalchemy import delete

from src.adapters.database import build_engine
from src.adapters.jobs import jobs
from src.api.main import create_app
from src.domain.ocr import OcrPage, OcrWord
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


def test_job_uses_a_temporary_profile_without_updating_the_saved_profile(
    job_app, profile_settings
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={
                "profile_id": profile_id,
                "profile_overrides": json.dumps({"font_size": 24, "bold": False}),
            },
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 202
        job_id = UUID(response.json()["id"])
        snapshot = job_app.state.jobs.get(job_id).profile
        assert snapshot.font_size == 24
        assert snapshot.bold is False
        assert snapshot.font == profile_settings["font"]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        output = Document(BytesIO(client.get(job["result_url"]).content))
        assert output.paragraphs[0].runs[0].font.size.pt == 24
        assert output.paragraphs[0].runs[0].bold is None
        saved = client.get(f"/profiles/{profile_id}").json()
        assert saved["font_size"] == profile_settings["font_size"]
        assert saved["bold"] is True
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "overrides",
    [
        '{"name":"ne pas modifier"}',
        '{"font_size":40}',
        '{"bold":null}',
        '{"line_spacing":true}',
        "no json",
    ],
)
def test_job_rejects_invalid_temporary_profile_settings(
    job_app, profile_settings, overrides
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "profile_overrides": overrides},
            files={"document": ("test.docx", _docx())},
        )
        assert response.status_code == 422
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


def test_preview_and_selected_pdf_pages_skip_an_unselected_visual_page(
    job_app, profile_settings
):
    source = build_pdf(
        b"10 10 m 30 30 l S",
        b"BT /F1 14 Tf 50 350 Td (Page deux) Tj ET",
        b"BT /F1 14 Tf 50 350 Td (Page trois) Tj ET",
    )
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        preview = client.post(
            "/adaptations/jobs/pdf-preview",
            data={"page": "2"},
            files={"document": ("test.pdf", source)},
        )
        assert preview.status_code == 200
        assert preview.json() == {
            "page_count": 3,
            "page": 2,
            "text": "Page deux",
            "limitation": None,
        }
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "pages": "3,2-3"},
            files={"document": ("test.pdf", source)},
        )
        assert response.status_code == 202
        assert response.json()["selected_pages"] == [2, 3]
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["selected_pages"] == [2, 3]
        assert job["status"] == "succeeded"
        result = client.get(job["result_url"])
        doc = Document(BytesIO(result.content))
        assert [p.text for p in doc.paragraphs] == ["Page deux", "Page trois"]
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize("selection", ["0", "3-1", "1--2", "1-1000000000"])
def test_job_api_rejects_invalid_page_selection(job_app, profile_settings, selection):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "pages": selection},
            files={"document": ("test.pdf", build_pdf(b""))},
        )
        assert response.status_code == 422
        client.delete(f"/profiles/{profile_id}")


@pytest.mark.parametrize(
    "submitted,normalized",
    [
        ("978-0-000-00000-2", "9780000000002"),
        ("0 8044 2957 x", "080442957X"),
        ("96385074", "96385074"),
        ("9780000000003", None),
        ("bad reference", None),
    ],
)
def test_job_api_validates_and_persists_book_reference(
    job_app, profile_settings, submitted, normalized
):
    with TestClient(job_app) as client:
        profile_id = client.post("/profiles", json=profile_settings).json()["id"]
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile_id, "isbn_ean": submitted},
            files={"document": ("test.docx", _docx())},
        )
        if normalized is None:
            assert response.status_code == 422
        else:
            assert response.status_code == 202
            assert response.json()["isbn_ean"] == normalized
            url = response.headers["Location"]
            assert client.get(url).json()["isbn_ean"] == normalized
        client.delete(f"/profiles/{profile_id}")


def test_hybrid_pdf_recovers_the_scanned_exercise_once(
    job_app, profile_settings, tesseract_available
):
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("hybride.pdf", build_scan(hybrid=True))},
        )
        assert response.status_code == 202
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded", job["error"]
        result = client.get(job["result_url"])
        output = Document(BytesIO(result.content))
        text = "\n".join(p.text for p in output.paragraphs)
        assert text.count("Exercice de lecture") == 1
        assert "Complète la phrase." in text
        assert "OCR" in text
        assert "Le chat dort." in text
        client.delete(f"/profiles/{profile['id']}")


def test_uncertain_ocr_words_are_highlighted_in_the_word_export(
    job_app, profile_settings, monkeypatch
):
    def recognize(_source, number):
        return OcrPage(number, ((OcrWord("Texte", False), OcrWord("incertain", True)),))

    monkeypatch.setattr("src.worker.main.recognize_pdf_page", recognize)
    with TestClient(job_app) as client:
        profile = client.post("/profiles", json=profile_settings).json()
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": ("test.pdf", build_scan())},
        )
        assert process_next_job(job_app.state.jobs, job_app.state.job_files)
        job = client.get(response.headers["Location"]).json()
        assert job["status"] == "succeeded"
        output = Document(BytesIO(client.get(job["result_url"]).content))
        runs = [run for p in output.paragraphs for run in p.runs]
        uncertain = next(run for run in runs if run.text == "incertain")
        known = next(run for run in runs if run.text == "Texte")
        assert uncertain.font.highlight_color is WD_COLOR_INDEX.YELLOW
        assert known.font.highlight_color is None
        client.delete(f"/profiles/{profile['id']}")
