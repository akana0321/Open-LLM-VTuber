"""control bridge namespace의 CORS 헤더를 exact-origin으로 제한한다."""

from __future__ import annotations

from collections.abc import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .settings import ControlBridgeRuntimeSettings

CONTROL_PATH_PREFIX = "/api/control/runtime"
CORS_HEADERS = (
    "access-control-allow-origin",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "access-control-allow-credentials",
)


class ControlBridgeCorsMiddleware(BaseHTTPMiddleware):
    """기존 wildcard CORS가 control API에 남지 않도록 namespace 응답만 보정한다."""

    def __init__(
        self,
        app,
        settings_provider: Callable[[], ControlBridgeRuntimeSettings],
    ) -> None:
        super().__init__(app)
        self._settings_provider = settings_provider

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith(CONTROL_PATH_PREFIX):
            return await call_next(request)

        if request.method == "OPTIONS":
            return self._preflight_response(request)

        response = await call_next(request)
        return self._apply_exact_origin_headers(request, response)

    def _preflight_response(self, request: Request) -> Response:
        response = Response(status_code=204)
        return self._apply_exact_origin_headers(request, response)

    def _apply_exact_origin_headers(
        self,
        request: Request,
        response: Response,
    ) -> Response:
        for header_name in CORS_HEADERS:
            if header_name in response.headers:
                del response.headers[header_name]

        settings = self._settings_provider()
        origin = request.headers.get("origin")
        if settings.allows_origin(origin):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = (
                "Authorization, Content-Type"
            )
            response.headers["Vary"] = "Origin"
        return response
