from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from src.open_llm_vtuber.runtime_control.middleware import ControlBridgeCorsMiddleware
from src.open_llm_vtuber.runtime_control.settings import ControlBridgeRuntimeSettings
from src.open_llm_vtuber.runtime_control.target_registry import (
    RuntimeControlTargetRegistry,
)
from src.open_llm_vtuber.server import RuntimeControlFrontendFiles


def test_control_cors_overwrites_global_wildcard_for_allowed_origin():
    settings = ControlBridgeRuntimeSettings(
        enabled=True,
        allowed_origin="http://127.0.0.1:5173",
        token="secret",
    )
    app = FastAPI()

    @app.get("/api/control/runtime/status")
    async def status():
        return {"status": "ok"}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        ControlBridgeCorsMiddleware,
        settings_provider=lambda: settings,
    )
    client = TestClient(app)

    response = client.get(
        "/api/control/runtime/status",
        headers={"Origin": "http://127.0.0.1:5173"},
    )

    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_control_cors_removes_global_wildcard_for_other_origin():
    settings = ControlBridgeRuntimeSettings(
        enabled=True,
        allowed_origin="http://127.0.0.1:5173",
        token="secret",
    )
    app = FastAPI()

    @app.get("/api/control/runtime/status")
    async def status():
        return {"status": "ok"}

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        ControlBridgeCorsMiddleware,
        settings_provider=lambda: settings,
    )
    client = TestClient(app)

    response = client.get(
        "/api/control/runtime/status",
        headers={"Origin": "http://localhost:5173"},
    )

    assert "access-control-allow-origin" not in response.headers


def test_injected_root_index_does_not_inherit_wildcard_cors(tmp_path):
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><head><title>x</title></head><body></body></html>",
        encoding="utf-8",
    )
    settings = ControlBridgeRuntimeSettings(
        enabled=True,
        allowed_origin="http://127.0.0.1:5173",
        token="secret",
    )
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        ControlBridgeCorsMiddleware,
        settings_provider=lambda: settings,
    )
    app.mount(
        "/",
        RuntimeControlFrontendFiles(
            directory=str(tmp_path),
            html=True,
            control_bridge_enabled=True,
            target_registry=RuntimeControlTargetRegistry(),
        ),
    )
    client = TestClient(app)

    response = client.get(
        "/",
        headers={"Origin": "http://evil.example"},
    )

    assert response.status_code == 200
    assert "register-runtime-control-target" in response.text
    assert "access-control-allow-origin" not in response.headers


def test_non_control_root_index_keeps_legacy_static_cors(tmp_path):
    (tmp_path / "index.html").write_text(
        "<!doctype html><html><head><title>x</title></head><body></body></html>",
        encoding="utf-8",
    )
    settings = ControlBridgeRuntimeSettings(
        enabled=False,
        allowed_origin="http://127.0.0.1:5173",
        token=None,
    )
    app = FastAPI()
    app.add_middleware(
        ControlBridgeCorsMiddleware,
        settings_provider=lambda: settings,
    )
    app.mount(
        "/",
        RuntimeControlFrontendFiles(
            directory=str(tmp_path),
            html=True,
            control_bridge_enabled=False,
            target_registry=RuntimeControlTargetRegistry(),
        ),
    )
    client = TestClient(app)

    response = client.get("/")

    assert "register-runtime-control-target" not in response.text
    assert response.headers["access-control-allow-origin"] == "*"
