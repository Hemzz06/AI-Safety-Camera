import pytest

from app.config import DEFAULT_CORS_ORIGINS, Settings, parse_cors_origins


def test_cors_defaults_allow_explicit_localhost_and_loopback_dev_origins():
    assert Settings().cors_origins == DEFAULT_CORS_ORIGINS
    assert "http://localhost:5173" in DEFAULT_CORS_ORIGINS
    assert "http://127.0.0.1:5173" in DEFAULT_CORS_ORIGINS


def test_cors_environment_value_must_be_an_explicit_json_origin_list(monkeypatch):
    monkeypatch.setenv("SAFETY_CAMERA_CORS_ORIGINS", '["http://localhost:5183/", "https://camera.example"]')
    assert Settings.from_environment().cors_origins == ["http://localhost:5183", "https://camera.example"]

    for raw in ('*', '"*"', '["*"]', '{"origin":"http://localhost:5173"}', '["file:///"]', '["http://host/path"]'):
        with pytest.raises(ValueError):
            parse_cors_origins(raw)
