from types import SimpleNamespace

from src.open_llm_vtuber.runtime_control.target_registry import (
    RuntimeControlTargetRegistry,
)


def test_register_duplicate_generation_is_idempotent():
    registry = RuntimeControlTargetRegistry()
    websocket = SimpleNamespace()
    context = SimpleNamespace()

    first = registry.register(
        client_uid="client-1",
        websocket=websocket,
        context=context,
        session_id="session",
        generation="generation",
    )
    second = registry.register(
        client_uid="client-1",
        websocket=websocket,
        context=context,
        session_id="session",
        generation="generation",
    )

    assert first is second
    assert registry.snapshot() == [first]


def test_handshake_ticket_validation():
    registry = RuntimeControlTargetRegistry()

    ticket = registry.issue_handshake_ticket(ui_origin="http://127.0.0.1:12393")

    assert (
        registry.is_valid_handshake_ticket(
            session_id=ticket.session_id,
            registration_token=ticket.registration_token,
            websocket_origin="http://127.0.0.1:12393",
        )
        is True
    )
    assert (
        registry.is_valid_handshake_ticket(
            session_id=ticket.session_id,
            registration_token="wrong",
            websocket_origin="http://127.0.0.1:12393",
        )
        is False
    )
    assert (
        registry.is_valid_handshake_ticket(
            session_id=ticket.session_id,
            registration_token=ticket.registration_token,
            websocket_origin="http://localhost:12393",
        )
        is False
    )
    assert (
        registry.is_valid_handshake_ticket(
            session_id=ticket.session_id,
            registration_token=ticket.registration_token,
            websocket_origin=None,
        )
        is False
    )


def test_reconnect_replaces_same_session_with_new_generation():
    registry = RuntimeControlTargetRegistry()

    first = registry.register(
        client_uid="old-client",
        websocket=SimpleNamespace(),
        context=SimpleNamespace(),
        session_id="session",
        generation="old-generation",
    )
    second = registry.register(
        client_uid="new-client",
        websocket=SimpleNamespace(),
        context=SimpleNamespace(),
        session_id="session",
        generation="new-generation",
    )

    assert first is not second
    assert registry.snapshot() == [second]


def test_apply_state_is_released_on_finish():
    registry = RuntimeControlTargetRegistry()
    target = registry.register(
        client_uid="client",
        websocket=SimpleNamespace(),
        context=SimpleNamespace(),
        session_id="session",
        generation="generation",
    )

    assert registry.begin_apply(target) is True
    assert registry.begin_apply(target) is False

    registry.finish_apply(target)

    assert registry.begin_apply(target) is True


def test_unregister_removes_target():
    registry = RuntimeControlTargetRegistry()
    registry.register(
        client_uid="client",
        websocket=SimpleNamespace(),
        context=SimpleNamespace(),
        session_id="session",
        generation="generation",
    )

    registry.unregister("client")

    assert registry.snapshot() == []
