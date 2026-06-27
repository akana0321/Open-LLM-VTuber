"""
Open-LLM-VTuber Server
========================
This module contains the WebSocket server for Open-LLM-VTuber, which handles
the WebSocket connections, serves static files, and manages the web tool.
It uses FastAPI for the server and Starlette for static file serving.
"""

import os
import shutil
from pathlib import Path

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response
from starlette.staticfiles import StaticFiles as StarletteStaticFiles

from .routes import init_client_ws_route, init_webtool_routes, init_proxy_route
from .service_context import ServiceContext
from .config_manager.utils import Config
from .runtime_control.errors import ControlBridgeConfigError
from .runtime_control.frontend_injection import inject_runtime_control_handshake
from .runtime_control.middleware import ControlBridgeCorsMiddleware
from .runtime_control.operation_coordinator import RuntimeOperationCoordinator
from .runtime_control.preset_catalog import RuntimePresetCatalog
from .runtime_control.router import init_runtime_control_router
from .runtime_control.settings import ControlBridgeRuntimeSettings
from .runtime_control.switch_service import RuntimeConfigSwitchService
from .runtime_control.target_registry import RuntimeControlTargetRegistry
from .websocket_handler import WebSocketHandler


# Create a custom StaticFiles class that adds CORS headers
class CORSStaticFiles(StarletteStaticFiles):
    """
    Static files handler that adds CORS headers to all responses.
    Needed because Starlette StaticFiles might bypass standard middleware.
    """

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)

        self._add_cors_headers(response)

        if path.endswith(".js"):
            response.headers["Content-Type"] = "application/javascript"

        return response

    def _add_cors_headers(self, response: Response) -> None:
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "*"


class AvatarStaticFiles(CORSStaticFiles):
    """
    Avatar files handler with security restrictions and CORS headers
    """

    async def get_response(self, path: str, scope):
        allowed_extensions = (".jpg", ".jpeg", ".png", ".gif", ".svg")
        if not any(path.lower().endswith(ext) for ext in allowed_extensions):
            return Response("Forbidden file type", status_code=403)
        response = await super().get_response(path, scope)
        return response


class RuntimeControlFrontendFiles(CORSStaticFiles):
    """control bridge가 켜진 경우 backend-served UI에만 target handshake를 주입한다."""

    def __init__(
        self,
        *args,
        control_bridge_enabled: bool = False,
        target_registry: RuntimeControlTargetRegistry | None = None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self._control_bridge_enabled = control_bridge_enabled
        self._target_registry = target_registry

    async def get_response(self, path: str, scope):
        if (
            not self._control_bridge_enabled
            or not self._target_registry
            or not _is_frontend_index_path(path)
        ):
            return await super().get_response(path, scope)

        index_path = Path(self.directory) / "index.html"
        if not index_path.exists():
            return await super().get_response(path, scope)

        html = index_path.read_text(encoding="utf-8")
        ui_origin = _origin_from_scope(scope)
        if not ui_origin:
            return await super().get_response(path, scope)

        ticket = self._target_registry.issue_handshake_ticket(ui_origin=ui_origin)
        injected = inject_runtime_control_handshake(
            html,
            session_id=ticket.session_id,
            registration_token=ticket.registration_token,
        )
        if injected is None:
            return await super().get_response(path, scope)

        response = Response(injected, media_type="text/html")
        response.headers["Cache-Control"] = "no-store"
        return response


class WebSocketServer:
    """
    API server for Open-LLM-VTuber. This contains the websocket endpoint for the client, hosts the web tool, and serves static files.

    Creates and configures a FastAPI app, registers all routes
    (WebSocket, web tools, proxy) and mounts static assets with CORS.

    Args:
        config (Config): Application configuration containing system settings.
        default_context_cache (ServiceContext, optional):
            Pre‑initialized service context for sessions' service context to reference to.
            **If omitted, `initialize()` method needs to be called to load service context.**

    Notes:
        - If default_context_cache is omitted, call `await initialize()` to load service context cache.
        - Use `clean_cache()` to clear and recreate the local cache directory.
    """

    def __init__(self, config: Config, default_context_cache: ServiceContext = None):
        self.app = FastAPI(title="Open-LLM-VTuber Server")  # Added title for clarity
        self.config = config
        try:
            self.control_bridge_settings = ControlBridgeRuntimeSettings.from_config(
                config
            )
        except ControlBridgeConfigError as exc:
            raise RuntimeError("Invalid control bridge configuration") from exc

        self.default_context_cache = (
            default_context_cache or ServiceContext()
        )  # Use provided context or initialize a new empty one waiting to be loaded
        # It will be populated during the initialize method call
        self.runtime_control_registry = RuntimeControlTargetRegistry()
        self.runtime_operation_coordinator = RuntimeOperationCoordinator()
        self.config_switch_service = RuntimeConfigSwitchService()
        self.ws_handler = WebSocketHandler(
            default_context_cache=self.default_context_cache,
            runtime_control_registry=self.runtime_control_registry,
            config_switch_service=self.config_switch_service,
            runtime_operation_coordinator=self.runtime_operation_coordinator,
        )
        system_config = config.system_config

        # Add global CORS middleware
        self.app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
        # control API는 같은 앱 안에 있어도 외부 origin에 노출되면 안 되므로 wildcard CORS를 덮어쓴다.
        self.app.add_middleware(
            ControlBridgeCorsMiddleware,
            settings_provider=lambda: self.control_bridge_settings,
        )

        # Include routes, passing the context instance
        # The context will be populated during the initialize step
        self.app.include_router(
            init_client_ws_route(
                default_context_cache=self.default_context_cache,
                ws_handler=self.ws_handler,
            ),
        )
        self.app.include_router(
            init_webtool_routes(default_context_cache=self.default_context_cache),
        )
        self.app.include_router(
            init_runtime_control_router(
                settings_provider=lambda: self.control_bridge_settings,
                target_registry=self.runtime_control_registry,
                preset_catalog=RuntimePresetCatalog(system_config.config_alts_dir),
                switch_service=self.config_switch_service,
                busy_checker=self.ws_handler.is_client_busy,
                operation_coordinator=self.runtime_operation_coordinator,
            )
        )

        # Initialize and include proxy routes if proxy is enabled
        if hasattr(system_config, "enable_proxy") and system_config.enable_proxy:
            # Construct the server URL for the proxy
            host = system_config.host
            port = system_config.port
            server_url = f"ws://{host}:{port}/client-ws"
            self.app.include_router(
                init_proxy_route(server_url=server_url),
            )

        # Mount cache directory first (to ensure audio file access)
        if not os.path.exists("cache"):
            os.makedirs("cache")
        self.app.mount(
            "/cache",
            CORSStaticFiles(directory="cache"),
            name="cache",
        )

        # Mount static files with CORS-enabled handlers
        self.app.mount(
            "/live2d-models",
            CORSStaticFiles(directory="live2d-models"),
            name="live2d-models",
        )
        self.app.mount(
            "/bg",
            CORSStaticFiles(directory="backgrounds"),
            name="backgrounds",
        )
        self.app.mount(
            "/avatars",
            AvatarStaticFiles(directory="avatars"),
            name="avatars",
        )

        # Mount web tool directory separately from frontend
        self.app.mount(
            "/web-tool",
            CORSStaticFiles(directory="web_tool", html=True),
            name="web_tool",
        )

        # Mount main frontend last (as catch-all)
        self.app.mount(
            "/",
            RuntimeControlFrontendFiles(
                directory="frontend",
                html=True,
                control_bridge_enabled=self.control_bridge_settings.enabled,
                target_registry=self.runtime_control_registry,
            ),
            name="frontend",
        )

    async def initialize(self):
        """Asynchronously load the service context from config.
        Calling this function is needed if default_context_cache was not provided to the constructor."""
        await self.default_context_cache.load_from_config(self.config)

    @staticmethod
    def clean_cache():
        """Clean the cache directory by removing and recreating it."""
        cache_dir = "cache"
        if os.path.exists(cache_dir):
            shutil.rmtree(cache_dir)
            os.makedirs(cache_dir)


def _is_frontend_index_path(path: str) -> bool:
    """root frontend의 index.html 응답에만 handshake injection을 제한한다."""
    normalized = path.strip("/")
    return normalized in {"", ".", "index.html"}


def _origin_from_scope(scope) -> str | None:
    """backend-served 문서의 실제 origin을 ticket에 묶기 위해 요청 host를 정규화한다."""
    headers = {
        key.decode("latin-1").lower(): value.decode("latin-1")
        for key, value in scope.get("headers", [])
    }
    host = headers.get("host")
    if not host:
        return None
    scheme = scope.get("scheme") or "http"
    return f"{scheme}://{host}"
