import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import request_limits

TEST_KEY = "local-test-credential-not-for-deployments"
AUTH = {"Authorization": f"Bearer {TEST_KEY}"}
TIMED_WORDS = [{"word": "Hello", "start": 0.0, "end": 0.4}]


@pytest.fixture
def api(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LEKHA_API_KEY", TEST_KEY)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    monkeypatch.setenv("LEKHA_ENABLE_API_DOCS", "0")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://client.example")
    module = importlib.reload(main)
    yield TestClient(module.app, raise_server_exceptions=False)


def test_health_is_public_and_processing_checks_key_before_parsing(api):
    assert api.get("/health").status_code == 200
    response = api.post("/api/v1/design", content=b"invalid", headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert api.post("/api/v1/design", headers=AUTH, json={"transcript": "Hello world."}).status_code == 200


def test_processing_fails_closed_if_key_missing(api, monkeypatch):
    monkeypatch.setenv("LEKHA_API_KEY", "")
    module = importlib.reload(main)
    assert TestClient(module.app).post("/api/v1/design", headers=AUTH).status_code == 503


def test_request_limits_apply_to_declared_and_streamed_lengths(api, monkeypatch):
    monkeypatch.setattr(request_limits, "MAX_JSON_BYTES", 64)
    monkeypatch.setattr(request_limits, "MAX_MULTIPART_BYTES", 128)
    assert api.post("/api/v1/design", headers=AUTH, content=b"x" * 65).status_code == 413
    streamed = api.post("/api/v1/design", headers=AUTH, content=iter([b"x" * 32, b"x" * 33]))
    assert streamed.status_code == 413
    assert api.post("/api/v1/transcribe", headers=AUTH, files={"video": ("clip.wav", b"x" * 128)}).status_code == 413


def test_processing_rate_is_bounded(api, monkeypatch):
    monkeypatch.setattr(request_limits, "REQUESTS_PER_MINUTE", 1)
    assert api.post("/api/v1/sync", headers=AUTH, json={"words": TIMED_WORDS}).status_code == 200
    limited = api.post("/api/v1/sync", headers=AUTH, json={"words": TIMED_WORDS})
    assert limited.status_code == 429
    assert limited.headers["retry-after"] == "60"


def test_validation_and_provider_errors_omit_private_details(api, monkeypatch):
    private = "private-caption-content"
    failure = api.post("/api/v1/sync", headers=AUTH, json={"words": [{"word": private, "start": 4, "end": 1}]})
    assert failure.status_code == 422
    assert private not in failure.text

    def fail(path, **_kwargs):
        raise RuntimeError(private)

    monkeypatch.setattr(main.engine, "transcribe", fail)
    response = api.post("/api/v1/transcribe", headers=AUTH, files={"video": ("clip.wav", b"synthetic")})
    assert response.status_code == 502
    assert private not in response.text


def test_processing_cleans_uploads_and_ass_output(api, tmp_path, monkeypatch):
    monkeypatch.setattr(main.tempfile, "tempdir", str(tmp_path))
    inputs = []

    def transcribe(path, **_kwargs):
        source = Path(path)
        assert source.read_bytes() == b"synthetic"
        inputs.append(source)
        return [{"word": "Caption {text} with a backslash \\", "start": 0.0, "end": 0.4}]

    monkeypatch.setattr(main.engine, "transcribe", transcribe)
    for route in ("transcribe", "process", "sync/ass"):
        response = api.post(f"/api/v1/{route}", headers=AUTH, files={"video": ("clip.wav", b"synthetic")})
        assert response.status_code == 200
    assert "｛text｝" in response.text
    assert response.headers["content-disposition"] == 'attachment; filename="lekha_subtitles.ass"'
    assert len(inputs) == 3 and all(not path.parent.exists() for path in inputs)
    assert list(tmp_path.glob("lekha-*")) == []


def test_cors_does_not_grant_unlisted_origins(api):
    allowed = api.options("/api/v1/design", headers={
        "Origin": "https://client.example",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization",
    })
    assert allowed.headers["access-control-allow-origin"] == "https://client.example"
    assert "access-control-allow-credentials" not in allowed.headers
    denied = api.options("/api/v1/design", headers={
        "Origin": "https://other.example", "Access-Control-Request-Method": "POST",
    })
    assert "access-control-allow-origin" not in denied.headers


def test_schema_and_docs_are_off_unless_enabled(api, monkeypatch):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert api.get(path).status_code == 404
    monkeypatch.setenv("LEKHA_ENABLE_API_DOCS", "1")
    module = importlib.reload(main)
    client = TestClient(module.app)
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_wildcard_cors_is_rejected_at_startup(api, monkeypatch):
    with monkeypatch.context() as env:
        env.setenv("ALLOWED_ORIGINS", "*")
        with pytest.raises(RuntimeError, match="explicit list"):
            importlib.reload(main)
    importlib.reload(main)
