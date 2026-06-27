from src.open_llm_vtuber.runtime_control.frontend_injection import (
    build_runtime_control_handshake_script,
    inject_runtime_control_handshake,
)


def test_injects_handshake_after_head_start():
    html = "<!doctype html><html><head><title>x</title></head><body></body></html>"

    injected = inject_runtime_control_handshake(
        html,
        session_id="session",
        registration_token="registration-token",
    )

    assert injected is not None
    assert "register-runtime-control-target" in injected
    assert "registration-token" in injected
    assert injected.index("register-runtime-control-target") < injected.index(
        "<title>x</title>"
    )
    assert "CONTROL_BRIDGE_TOKEN" not in injected


def test_missing_head_fails_closed():
    html = "<html><body></body></html>"

    assert (
        inject_runtime_control_handshake(
            html,
            session_id="session",
            registration_token="registration-token",
        )
        is None
    )


def test_build_script_escapes_server_issued_values():
    script = build_runtime_control_handshake_script(
        session_id='session"',
        registration_token='token"',
    )

    assert 'session\\"' in script
    assert 'token\\"' in script
