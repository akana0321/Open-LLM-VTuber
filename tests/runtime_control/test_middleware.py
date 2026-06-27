from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.cors import CORSMiddleware

from src.open_llm_vtuber.runtime_control.middleware import ControlBridgeCorsMiddleware
from src.open_llm_vtuber.runtime_control.settings import ControlBridgeRuntimeSettings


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

