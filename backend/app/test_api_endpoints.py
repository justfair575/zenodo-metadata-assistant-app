"""Testes dos endpoints da API sem chamadas a serviços externos."""

from fastapi.testclient import TestClient

from app import main


client = TestClient(main.app)


def test_health_endpoint_returns_ok():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_analyze_endpoint_delegates_to_github_service(monkeypatch):
    async def fake_analyze(request):
        return {"repository": {"full_name": "owner/repo"}, "dataset_candidates": []}

    monkeypatch.setattr(main, "analyze_github_repository", fake_analyze)
    response = client.post("/api/v1/analyze", json={"url": "https://github.com/owner/repo"})

    assert response.status_code == 200
    assert response.json()["repository"]["full_name"] == "owner/repo"


def test_analyze_endpoint_rejects_non_github_url():
    response = client.post("/api/v1/analyze", json={"url": "https://example.com/owner/repo"})

    assert response.status_code == 422


def test_extract_endpoint_returns_repository_and_metadata(monkeypatch):
    async def fake_analyze(request):
        return {
            "repository": {"full_name": "owner/repo"},
            "inventory": {"total_files": 1},
            "dataset_candidates": [],
            "warnings": [],
        }

    async def fake_extract(repository_data):
        return type("Metadata", (), {"model_dump": lambda self: {"title": {"value": "Dados"}}})()

    monkeypatch.setattr(main, "analyze_github_repository", fake_analyze)
    monkeypatch.setattr(main, "extract_repository_metadata", fake_extract)
    response = client.post("/api/v1/extract", json={"url": "https://github.com/owner/repo"})

    assert response.status_code == 200
    assert response.json()["metadata"]["title"]["value"] == "Dados"


def test_inspect_dataset_endpoint_returns_inspection_and_quality(monkeypatch):
    async def fake_analyze(request, read_metadata_files=True):
        return {"repository": {"full_name": "owner/repo"}}

    async def fake_inspect(repository_data, request):
        return {"dataset": {"path": request.dataset_path, "format": ".csv"}}

    monkeypatch.setattr(main, "analyze_github_repository", fake_analyze)
    monkeypatch.setattr(main, "inspect_dataset_in_repository", fake_inspect)
    monkeypatch.setattr(main, "assess_dataset_quality", lambda dataset: {"valid": True, "errors": [], "warnings": []})
    response = client.post(
        "/api/v1/inspect-dataset",
        json={"url": "https://github.com/owner/repo", "dataset_path": "data.csv"},
    )

    assert response.status_code == 200
    assert response.json()["dataset"]["path"] == "data.csv"
    assert response.json()["quality"]["valid"] is True


def test_extract_dataset_endpoint_rejects_bad_dataset_quality(monkeypatch):
    async def fake_analyze(request):
        return {"repository": {}, "inventory": {}, "dataset_candidates": [], "warnings": []}

    async def fake_inspect(repository_data, request):
        return {"dataset": {"path": request.dataset_path, "format": ".csv"}}

    monkeypatch.setattr(main, "analyze_github_repository", fake_analyze)
    monkeypatch.setattr(main, "inspect_dataset_in_repository", fake_inspect)
    monkeypatch.setattr(main, "assess_dataset_quality", lambda dataset: {"valid": False, "errors": ["sem colunas"], "warnings": []})
    response = client.post(
        "/api/v1/extract-dataset",
        json={"url": "https://github.com/owner/repo", "dataset_path": "data.csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["message"] == "Dataset com problemas estruturais."


def test_orcid_authorize_redirects_to_authorization_url(monkeypatch):
    monkeypatch.setattr(main, "create_orcid_authorization_url", lambda: "https://sandbox.orcid.org/oauth/authorize?state=test")

    response = client.get("/api/v1/orcid/authorize", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["location"].startswith("https://sandbox.orcid.org/oauth/authorize")


def test_orcid_callback_requires_code_and_state():
    response = client.get("/api/v1/orcid/callback")

    assert response.status_code == 400
    assert "state" in response.text


def test_orcid_callback_reports_user_denial_and_consumes_state(monkeypatch):
    consumed = []
    monkeypatch.setattr(main, "consume_orcid_state", lambda state: consumed.append(state) or True)

    response = client.get("/api/v1/orcid/callback?error=access_denied&state=state-123")

    assert response.status_code == 400
    assert '"status": "error"' in response.text
    assert consumed == ["state-123"]


def test_orcid_callback_returns_authenticated_creator_to_popup(monkeypatch):
    async def fake_exchange(*, code, state):
        assert code == "auth-code"
        assert state == "valid-state"
        return {
            "orcid": "0000-0002-1825-0097",
            "name": "Ana Exemplo",
            "creator_session_token": "opaque-session",
        }

    monkeypatch.setattr(main, "exchange_orcid_authorization_code", fake_exchange)
    response = client.get("/api/v1/orcid/callback?code=auth-code&state=valid-state")

    assert response.status_code == 200
    assert '"status": "authenticated"' in response.text
    assert '"name": "Ana Exemplo"' in response.text
    assert '"orcid_id": "0000-0002-1825-0097"' in response.text
    assert '"creator_session_token": "opaque-session"' in response.text


def test_orcid_callback_rejects_invalid_or_reused_state(monkeypatch):
    async def fake_exchange(*, code, state):
        raise ValueError("state inválido ou já utilizado")

    monkeypatch.setattr(main, "exchange_orcid_authorization_code", fake_exchange)
    response = client.get("/api/v1/orcid/callback?code=auth-code&state=bad-state")

    assert response.status_code == 400
    assert '"status": "error"' in response.text
    assert "state inválido" in response.text


def test_orcid_callback_reports_exchange_failure(monkeypatch):
    async def fake_exchange(*, code, state):
        raise RuntimeError("ORCID indisponível")

    monkeypatch.setattr(main, "exchange_orcid_authorization_code", fake_exchange)
    response = client.get("/api/v1/orcid/callback?code=auth-code&state=valid-state")

    assert response.status_code == 502
    assert '"status": "error"' in response.text
