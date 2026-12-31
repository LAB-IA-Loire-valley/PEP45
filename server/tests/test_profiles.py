from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app


def test_profile_can_be_created_listed_updated_and_deleted(client, profile_settings):
    created = client.post("/profiles", json=profile_settings)
    assert created.status_code == 201
    profile_id = created.json()["id"]
    url = f"/profiles/{profile_id}"
    assert created.headers["Location"] == url
    assert client.get(url).json() == {
        "id": profile_id,
        "author": None,
        "uppercase": False,
        "letter_spacing": None,
        "grayscale": False,
        "preserve_script": False,
        "box_source_bold": False,
        "source_bold_emphasis": None,
        "source_underline_emphasis": "preserve",
        "heading_font_size": None,
        "page_layout": None,
        "max_exercises_per_page": None,
        "fit_tables": False,
        "table_border_width": None,
        "reading_aids": None,
        "transcriber_note": None,
        "black_title_banner": False,
        "simplify_instructions": False,
        **profile_settings,
    }
    assert created.json() in client.get("/profiles").json()

    updated = client.put(url, json={**profile_settings, "font_size": 28})
    assert updated.status_code == 200
    assert client.get(url).json()["font_size"] == 28

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert updated.json() not in client.get("/profiles").json()


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "   "),
        ("author", "   "),
        ("author", "a" * 121),
        ("font", ""),
        ("font_size", 37),
        ("font_size", 18.5),
        ("heading_font_size", 37),
        ("black_title_banner", "oui"),
        ("simplify_instructions", "oui"),
        ("bold", "oui"),
        ("line_spacing", 1.2),
        ("line_spacing", True),
        ("uppercase", "oui"),
        ("letter_spacing", -1),
        ("letter_spacing", 6),
        ("letter_spacing", 1.5),
        ("letter_spacing", True),
        ("grayscale", 1),
        ("preserve_script", "oui"),
        ("box_source_bold", "oui"),
        ("source_bold_emphasis", "circle"),
        ("source_underline_emphasis", None),
        ("fit_tables", "oui"),
        ("table_border_width", True),
        ("table_border_width", 0.75),
        ("table_border_width", 3),
    ],
)
def test_profile_rejects_invalid_settings(client, profile_settings, field, value):
    response = client.post("/profiles", json={**profile_settings, field: value})
    assert response.status_code == 422


def test_missing_profile_returns_404_for_each_operation(client, profile_settings):
    url = f"/profiles/{uuid4()}"
    assert client.get(url).status_code == 404
    assert client.put(url, json=profile_settings).status_code == 404
    assert client.delete(url).status_code == 404


def test_profile_persists_across_app_instances(client, database_url, profile_settings):
    profile_id = client.post("/profiles", json=profile_settings).json()["id"]
    with TestClient(create_app(database_url=database_url)) as reopened:
        assert reopened.get(f"/profiles/{profile_id}").json()["font"] == "Luciole"
    client.delete(f"/profiles/{profile_id}")


def test_author_is_saved_and_survives_updates_from_older_clients(
    client, database_url, profile_settings
):
    created = client.post(
        "/profiles", json={**profile_settings, "author": "  Camille Dupont  "}
    )
    assert created.status_code == 201
    profile_id = created.json()["id"]
    assert created.json()["author"] == "Camille Dupont"
    url = f"/profiles/{profile_id}"
    updated = client.put(url, json={**profile_settings, "font_size": 26})
    assert updated.json()["author"] == "Camille Dupont"
    with TestClient(create_app(database_url=database_url)) as reopened:
        assert reopened.get(url).json()["author"] == "Camille Dupont"
    cleared = client.put(url, json={**profile_settings, "author": None})
    assert cleared.status_code == 200
    assert cleared.json()["author"] is None
    client.delete(url)


def test_advanced_typography_persists_and_can_be_reset(client, profile_settings):
    advanced = {
        "uppercase": True,
        "letter_spacing": 5,
        "grayscale": True,
        "preserve_script": True,
        "black_title_banner": True,
        "simplify_instructions": True,
    }
    profile = client.post("/profiles", json={**profile_settings, **advanced})
    assert profile.status_code == 201
    url = f"/profiles/{profile.json()['id']}"
    saved = client.put(url, json={**profile_settings, "font_size": 24}).json()
    assert {key: saved[key] for key in advanced} == advanced

    defaults = {**dict.fromkeys(advanced, False), "letter_spacing": None}
    reset = client.put(url, json={**profile_settings, **defaults})
    assert reset.status_code == 200
    assert client.get(url).json() == reset.json()
    assert {key: reset.json()[key] for key in advanced} == defaults
    client.delete(url)


def test_transcriber_note_is_stored_in_the_profile(client, profile_settings):
    response = client.post(
        "/profiles",
        json={**profile_settings, "transcriber_note": " Le cadre remplace le gras. "},
    )
    assert response.status_code == 201
    assert response.json()["transcriber_note"] == "Le cadre remplace le gras."
    assert (
        client.get(response.headers["Location"]).json()["transcriber_note"]
        == "Le cadre remplace le gras."
    )
