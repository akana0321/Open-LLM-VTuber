import asyncio
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.open_llm_vtuber.runtime_control.operation_coordinator import (
    RuntimeOperationCoordinator,
)
from src.open_llm_vtuber.runtime_control.preset_catalog import RuntimePresetCatalog
from src.open_llm_vtuber.runtime_control.router import init_runtime_control_router
from src.open_llm_vtuber.runtime_control.settings import ControlBridgeRuntimeSettings
from src.open_llm_vtuber.runtime_control.target_registry import (
    RuntimeControlTargetRegistry,
)


class SpySwitchService:
    """router가 실제 config switch 대신 공유 service를 호출하는지만 검증한다."""

    def __init__(self):
        self.calls = []

    async def apply(self, **kwargs):
        self.calls.append(kwargs)


class FailingSwitchService:
    """apply 실패 후 예약 상태가 정리되는지 검증하기 위한 service다."""

    async def apply(self, **kwargs):
        raise RuntimeError("boom")


def _app(
    *,
    tmp_path,
    settings,
    registry,
    switch_service,
    busy_checker=None,
    operation_coordinator=None,
):
    operation_coordinator = operation_coordinator or RuntimeOperationCoordinator()
    app = FastAPI()
    app.include_router(
        init_runtime_control_router(
            settings_provider=lambda: settings,
            target_registry=registry,
            preset_catalog=RuntimePresetCatalog(str(tmp_path)),
            switch_service=switch_service,
            busy_checker=busy_checker or (lambda _client_uid: False),
            operation_coordinator=operation_coordinator,
        )
    )
    return TestClient(app)


def _write_preset(tmp_path, name="luna.yaml"):
    (tmp_path / name).write_text(
        """
character_config:
  conf_name: Luna
  live2d_model_name: luna_model
""".strip(),
        encoding="utf-8",
    )


def _settings(enabled=True):
    return ControlBridgeRuntimeSettings(
        enabled=enabled,
        allowed_origin="http://127.0.0.1:5173",
        token="secret",
    )


def _register_target(registry):
    return registry.register(
        client_uid="client",
        websocket=SimpleNamespace(),
        context=SimpleNamespace(),
        session_id="session",
        generation="generation",
    )


def test_status_requires_valid_token(tmp_path):
    registry = RuntimeControlTargetRegistry()
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=SpySwitchService(),
    )

    response = client.get("/api/control/runtime/status")

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_control_token"
    assert response.headers["www-authenticate"] == "Bearer"


def test_status_reports_ready_target(tmp_path):
    registry = RuntimeControlTargetRegistry()
    _register_target(registry)
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=SpySwitchService(),
    )

    response = client.get(
        "/api/control/runtime/status",
        headers={"Authorization": "Bearer secret"},
    )

    assert response.status_code == 200
    assert response.json()["target_state"] == "ready"
    assert response.json()["active_preset"] == "conf.yaml"


def test_apply_preset_invokes_shared_switch_service(tmp_path):
    _write_preset(tmp_path)
    registry = RuntimeControlTargetRegistry()
    _register_target(registry)
    switch_service = SpySwitchService()
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=switch_service,
    )

    response = client.post(
        "/api/control/runtime/apply-preset",
        headers={"Authorization": "Bearer secret"},
        json={"preset": "luna.yaml"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "applied": True,
        "preset": "luna.yaml",
        "target_state": "ready",
    }
    assert len(switch_service.calls) == 1
    assert switch_service.calls[0]["preset_name"] == "luna.yaml"


def test_invalid_preset_does_not_invoke_switch_service(tmp_path):
    registry = RuntimeControlTargetRegistry()
    _register_target(registry)
    switch_service = SpySwitchService()
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=switch_service,
    )

    response = client.post(
        "/api/control/runtime/apply-preset",
        headers={"Authorization": "Bearer secret"},
        json={"preset": "../luna.yaml"},
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_preset"
    assert switch_service.calls == []


def test_chat_reservation_makes_apply_fail_closed(tmp_path):
    _write_preset(tmp_path)
    registry = RuntimeControlTargetRegistry()
    _register_target(registry)
    switch_service = SpySwitchService()
    operation_coordinator = RuntimeOperationCoordinator()
    asyncio.run(operation_coordinator.reserve_chat_start("client"))
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=switch_service,
        operation_coordinator=operation_coordinator,
    )

    response = client.post(
        "/api/control/runtime/apply-preset",
        headers={"Authorization": "Bearer secret"},
        json={"preset": "luna.yaml"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "control_session_busy"
    assert switch_service.calls == []
    assert registry.snapshot()[0].apply_in_progress is False


def test_apply_failure_releases_busy_state(tmp_path):
    _write_preset(tmp_path)
    registry = RuntimeControlTargetRegistry()
    _register_target(registry)
    operation_coordinator = RuntimeOperationCoordinator()
    client = _app(
        tmp_path=tmp_path,
        settings=_settings(),
        registry=registry,
        switch_service=FailingSwitchService(),
        operation_coordinator=operation_coordinator,
    )

    response = client.post(
        "/api/control/runtime/apply-preset",
        headers={"Authorization": "Bearer secret"},
        json={"preset": "luna.yaml"},
    )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "control_apply_failed"
    assert registry.snapshot()[0].apply_in_progress is False
    assert operation_coordinator.is_apply_reserved("client") is False
