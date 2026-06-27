from types import SimpleNamespace

import pytest

from src.open_llm_vtuber.runtime_control.errors import ControlBridgeConfigError
from src.open_llm_vtuber.runtime_control.settings import (
    CONTROL_BRIDGE_TOKEN_ENV,
    ControlBridgeRuntimeSettings,
)


def _config(*, enabled=True, host="localhost", allowed_origin="http://127.0.0.1:5173"):
    return SimpleNamespace(
        system_config=SimpleNamespace(host=host),
        control_bridge=SimpleNamespace(
            enabled=enabled,
            allowed_origin=allowed_origin,
        ),
    )


def test_disabled_bridge_does_not_require_token(monkeypatch):
    monkeypatch.delenv(CONTROL_BRIDGE_TOKEN_ENV, raising=False)

    settings = ControlBridgeRuntimeSettings.from_config(_config(enabled=False))

    assert settings.enabled is False
    with pytest.raises(ControlBridgeConfigError):
        settings.require_enabled()


def test_enabled_bridge_requires_loopback_host(monkeypatch):
    monkeypatch.setenv(CONTROL_BRIDGE_TOKEN_ENV, "secret")

    with pytest.raises(ControlBridgeConfigError):
        ControlBridgeRuntimeSettings.from_config(_config(host="0.0.0.0"))


def test_enabled_bridge_requires_token(monkeypatch):
    monkeypatch.delenv(CONTROL_BRIDGE_TOKEN_ENV, raising=False)

    with pytest.raises(ControlBridgeConfigError):
        ControlBridgeRuntimeSettings.from_config(_config(host="127.0.0.1"))


def test_token_compare_and_exact_origin(monkeypatch):
    monkeypatch.setenv(CONTROL_BRIDGE_TOKEN_ENV, "secret-token")

    settings = ControlBridgeRuntimeSettings.from_config(_config(host="::1"))

    assert settings.verify_token("secret-token") is True
    assert settings.verify_token("wrong") is False
    assert settings.allows_origin("http://127.0.0.1:5173") is True
    assert settings.allows_origin("http://localhost:5173") is False

