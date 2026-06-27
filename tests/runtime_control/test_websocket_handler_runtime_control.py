import asyncio
from types import SimpleNamespace

from src.open_llm_vtuber.runtime_control.target_registry import (
    RuntimeControlTargetRegistry,
)
from src.open_llm_vtuber.websocket_handler import WebSocketHandler


class SpySwitchService:
    """WebSocket switch 경로가 공유 service로 위임되는지 기록한다."""

    def __init__(self):
        self.calls = []

    async def apply(self, **kwargs):
        self.calls.append(kwargs)


def test_register_runtime_control_target_message():
    registry = RuntimeControlTargetRegistry()
    handler = WebSocketHandler(
        default_context_cache=SimpleNamespace(),
        runtime_control_registry=registry,
        config_switch_service=SpySwitchService(),
    )
    websocket = SimpleNamespace()
    handler.client_contexts["client"] = SimpleNamespace()
    ticket = registry.issue_handshake_ticket()

    asyncio.run(
        handler._handle_runtime_control_target_registration(
            websocket,
            "client",
            {
                "type": "register-runtime-control-target",
                "control_session_id": ticket.session_id,
                "generation": "generation",
                "registration_token": ticket.registration_token,
            },
        )
    )

    targets = registry.snapshot()
    assert len(targets) == 1
    assert targets[0].client_uid == "client"
    assert targets[0].session_id == ticket.session_id
    assert targets[0].generation == "generation"


def test_register_runtime_control_target_rejects_unissued_ticket():
    registry = RuntimeControlTargetRegistry()
    handler = WebSocketHandler(
        default_context_cache=SimpleNamespace(),
        runtime_control_registry=registry,
        config_switch_service=SpySwitchService(),
    )
    handler.client_contexts["client"] = SimpleNamespace()

    asyncio.run(
        handler._handle_runtime_control_target_registration(
            SimpleNamespace(),
            "client",
            {
                "type": "register-runtime-control-target",
                "control_session_id": "session",
                "generation": "generation",
                "registration_token": "forged",
            },
        )
    )

    assert registry.snapshot() == []


def test_switch_config_uses_shared_service_and_updates_active_preset():
    registry = RuntimeControlTargetRegistry()
    switch_service = SpySwitchService()
    handler = WebSocketHandler(
        default_context_cache=SimpleNamespace(),
        runtime_control_registry=registry,
        config_switch_service=switch_service,
    )
    websocket = SimpleNamespace()
    context = SimpleNamespace()
    handler.client_contexts["client"] = context
    registry.register(
        client_uid="client",
        websocket=websocket,
        context=context,
        session_id="session",
        generation="generation",
    )

    asyncio.run(
        handler._handle_config_switch(
            websocket,
            "client",
            {"type": "switch-config", "file": "luna.yaml"},
        )
    )

    assert len(switch_service.calls) == 1
    assert switch_service.calls[0]["preset_name"] == "luna.yaml"
    assert registry.snapshot()[0].active_preset == "luna.yaml"
