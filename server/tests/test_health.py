from fastapi.testclient import TestClient

from src.api.main import create_app


def test_health_reports_api_is_running():
    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
