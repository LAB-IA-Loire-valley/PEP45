from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def source_docx():
    document = Document()
    instruction = document.add_paragraph("Complète : ")
    instruction.add_run("______").underline = True
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Une donnée"
    document.sections[0].header.paragraphs[0].text = "Page 12"
    data = BytesIO()
    document.save(data)
    return data.getvalue()


@pytest.fixture
def profile_id(client, profile_settings):
    profile = client.post("/profiles", json=profile_settings)
    identifier = profile.json()["id"]
    yield identifier
    client.delete(f"/profiles/{identifier}")


def adapt(client, profile_id, name, content):
    return client.post(
        "/adaptations/docx",
        data={"profile_id": str(profile_id)},
        files={"document": (name, content, DOCX_TYPE)},
    )


def test_adaptation_applies_profile_without_removing_document_content(
    client, profile_id, source_docx
):
    response = adapt(client, profile_id, "exemple.docx", source_docx)
    assert response.status_code == 200
    assert response.headers["content-type"] == DOCX_TYPE
    assert "attachment" in response.headers["content-disposition"]
    output = Document(BytesIO(response.content))
    instruction = output.paragraphs[0]
    cell = output.tables[0].cell(0, 0).paragraphs[0]
    header = output.sections[0].header.paragraphs[0]
    assert [instruction.text, cell.text, header.text] == [
        "Complète : ______",
        "Une donnée",
        "Page 12",
    ]
    assert instruction.runs[1].underline is True
    for paragraph in [instruction, cell, header]:
        assert paragraph.paragraph_format.line_spacing == 1.5
        for run in paragraph.runs:
            assert run.font.name == "Luciole"
            assert run.font.size.pt == 22
            assert run.bold is True


def test_adaptation_returns_404_for_unknown_profile(client, source_docx):
    assert adapt(client, uuid4(), "exemple.docx", source_docx).status_code == 404


@pytest.mark.parametrize(
    "filename,status", [("exemple.pdf", 415), ("exemple.docx", 422)]
)
def test_adaptation_rejects_unsupported_or_corrupt_input(
    client, profile_id, filename, status
):
    assert adapt(client, profile_id, filename, b"invalid").status_code == status


def test_adaptation_rejects_oversized_input(
    client, profile_id, source_docx, monkeypatch
):
    monkeypatch.setattr("src.api.adaptations.MAX_SOURCE_BYTES", 100)
    assert adapt(client, profile_id, "exemple.docx", source_docx).status_code == 413


def test_adaptation_rejects_oversized_expanded_docx(
    client, profile_id, source_docx, monkeypatch
):
    monkeypatch.setattr("src.adapters.word.MAX_EXPANDED_BYTES", 100)
    assert adapt(client, profile_id, "exemple.docx", source_docx).status_code == 413


def test_disabled_global_bold_preserves_existing_emphasis(
    client, profile_settings, source_docx
):
    source = Document(BytesIO(source_docx))
    source.paragraphs[0].runs[1].bold = True
    data = BytesIO()
    source.save(data)

    profile = client.post("/profiles", json={**profile_settings, "bold": False})
    identifier = profile.json()["id"]
    response = adapt(client, identifier, "exemple.docx", data.getvalue())

    assert response.status_code == 200
    paragraph = Document(BytesIO(response.content)).paragraphs[0]
    assert paragraph.runs[0].bold is None
    assert paragraph.runs[1].bold is True
    client.delete(f"/profiles/{identifier}")
