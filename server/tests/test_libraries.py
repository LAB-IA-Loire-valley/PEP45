from io import BytesIO
from uuid import UUID

from docx import Document


def test_profile_search_pages_without_duplicates(client, profile_settings):
    ids = []
    for i in range(5):
        ids.append(
            client.post(
                "/profiles", json={**profile_settings, "name": f"ZZ UX {i}"}
            ).json()["id"]
        )
    first = client.get("/profiles/search", params={"q": "ZZ UX", "limit": 2})
    assert first.status_code == 200
    data = first.json()
    second = client.get(
        "/profiles/search",
        params={"q": "ZZ UX", "limit": 2, "cursor": data["next_cursor"]},
    ).json()
    third = client.get(
        "/profiles/search",
        params={"q": "ZZ UX", "limit": 2, "cursor": second["next_cursor"]},
    ).json()
    assert [p["id"] for p in data["items"] + second["items"] + third["items"]] == ids
    assert third["next_cursor"] is None
    assert (
        client.get("/profiles/search?q=ZZ%20UX%204").json()["items"][0]["id"] == ids[4]
    )
    assert client.get("/profiles/search?cursor=invalid").status_code == 422
    for id in ids:
        client.delete("/profiles/" + id)


def test_history_keeps_document_name_and_profile_after_profile_deletion(
    client, profile_settings, tmp_path
):
    from src.adapters.storage.job_files import JobFiles

    client.app.state.job_files = JobFiles(tmp_path)
    profile = client.post(
        "/profiles", json={**profile_settings, "name": "Profil historique"}
    ).json()
    doc = Document()
    doc.add_paragraph("Lis.")
    data = BytesIO()
    doc.save(data)
    ids = []
    for name in ["manuel-alpha.docx", "manuel-beta.docx", "autre.docx"]:
        response = client.post(
            "/adaptations/jobs",
            data={"profile_id": profile["id"]},
            files={"document": (name, data.getvalue())},
        )
        assert response.status_code == 202
        ids.append(response.json()["id"])
    client.delete("/profiles/" + profile["id"])
    page = client.get("/adaptations/jobs", params={"q": "manuel-", "limit": 1}).json()
    assert len(page["items"]) == 1
    assert page["items"][0]["document_name"] == "manuel-beta.docx"
    assert page["items"][0]["profile_name"] == "Profil historique"
    next = client.get(
        "/adaptations/jobs",
        params={"q": "manuel-", "limit": 1, "cursor": page["next_cursor"]},
    ).json()
    assert next["items"][0]["id"] == ids[0]
    assert next["next_cursor"] is None
    assert client.get("/adaptations/jobs?cursor=invalid").status_code == 422
    from sqlalchemy import delete

    from src.adapters.storage.jobs import jobs

    with client.app.state.jobs.engine.begin() as conn:
        conn.execute(delete(jobs).where(jobs.c.id.in_([UUID(x) for x in ids])))
