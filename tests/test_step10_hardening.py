"""Step 10: hardening & documentation-related smoke checks."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from uab import __version__
from uab.adapters.registry import registry
from uab.server import create_app


def test_version_is_set():
    assert __version__ == "0.1.0"


def test_readme_exists_and_mentions_key_concepts():
    readme = Path(__file__).resolve().parents[1] / "README.md"
    assert readme.is_file()
    text = readme.read_text()
    for needle in [
        "Thin LLM provider",
        "ChatGPT",
        "Gemini",
        "Grok",
        "OpenAI-compatible",
        "Hermes",
        "OpenHands",
        "uab start",
        "BrowserMode",
        "ManagedBrowserMode",
    ]:
        assert needle in text, f"README missing: {needle}"


def test_default_config_loads():
    cfg_path = Path(__file__).resolve().parents[1] / "config" / "default.yaml"
    assert cfg_path.is_file()
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)
    assert cfg["server"]["host"] == "127.0.0.1"
    assert cfg["server"]["port"] == 3927
    assert cfg["browser"]["mode"] == "managed"
    assert "security" in cfg
    assert cfg["security"]["approval_mode"] in ("off", "on-new-session", "always")


def test_all_three_providers_registered():
    providers = registry.list_providers()
    assert set(providers) == {"chatgpt", "gemini", "grok"}
    models = registry.list_models()
    assert "chatgpt" in models
    assert "gemini-2.5-pro" in models
    assert "grok-3" in models


def test_app_factory_without_provider_returns_503_on_chat():
    from fastapi.testclient import TestClient

    app = create_app(provider_service=None)
    with TestClient(app) as client:
        r = client.post(
            "/v1/chat/completions",
            json={"model": "chatgpt", "messages": [{"role": "user", "content": "hi"}]},
        )
        assert r.status_code == 503


def test_health_always_works():
    from fastapi.testclient import TestClient

    app = create_app(provider_service=None)
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
