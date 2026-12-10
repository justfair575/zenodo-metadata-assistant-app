"""Testes unitários da criação e utilização única do state OAuth ORCID."""

from urllib.parse import parse_qs, urlparse

import pytest

from app import orcid_service


def test_authorization_url_contains_oauth_parameters_and_one_time_state(monkeypatch):
    monkeypatch.setattr(orcid_service, "ORCID_CLIENT_ID", "APP-TEST")
    monkeypatch.setattr(orcid_service, "ORCID_CLIENT_SECRET", "secret")
    monkeypatch.setattr(orcid_service, "ORCID_API_BASE_URL", "https://sandbox.orcid.org")
    monkeypatch.setattr(orcid_service, "ORCID_REDIRECT_URI", "https://app.example/callback")

    authorization_url = orcid_service.create_orcid_authorization_url()
    parameters = parse_qs(urlparse(authorization_url).query)
    state = parameters["state"][0]

    assert urlparse(authorization_url).netloc == "sandbox.orcid.org"
    assert parameters["client_id"] == ["APP-TEST"]
    assert parameters["response_type"] == ["code"]
    assert parameters["scope"] == ["/authenticate"]
    assert parameters["redirect_uri"] == ["https://app.example/callback"]
    assert orcid_service.consume_orcid_state(state) is True
    assert orcid_service.consume_orcid_state(state) is False


def test_authorization_url_rejects_missing_credentials(monkeypatch):
    monkeypatch.setattr(orcid_service, "ORCID_CLIENT_ID", "")
    monkeypatch.setattr(orcid_service, "ORCID_CLIENT_SECRET", "")
    monkeypatch.setattr(orcid_service, "ORCID_REDIRECT_URI", "https://app.example/callback")

    with pytest.raises(RuntimeError, match="ORCID_CLIENT_ID"):
        orcid_service.create_orcid_authorization_url()
