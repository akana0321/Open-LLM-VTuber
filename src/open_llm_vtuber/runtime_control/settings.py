"""제어 브리지 설정과 인증 토큰 검증을 담당한다."""

from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from urllib.parse import urlparse

from ..config_manager import Config
from .errors import ControlBridgeConfigError

CONTROL_BRIDGE_TOKEN_ENV = "CONTROL_BRIDGE_TOKEN"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class ControlBridgeRuntimeSettings:
    """런타임에서 사용할 제어 브리지 설정과 로컬 secret을 보관한다."""

    enabled: bool
    allowed_origin: str | None
    token: str | None

    @classmethod
    def from_config(cls, config: Config) -> "ControlBridgeRuntimeSettings":
        """Pydantic config와 환경변수에서 런타임 설정을 구성한다."""
        bridge_config = getattr(config, "control_bridge", None)
        enabled = bool(getattr(bridge_config, "enabled", False))
        allowed_origin = getattr(bridge_config, "allowed_origin", None)
        token = os.getenv(CONTROL_BRIDGE_TOKEN_ENV)
        settings = cls(
            enabled=enabled,
            allowed_origin=allowed_origin.strip() if allowed_origin else None,
            token=token.strip() if token else None,
        )
        settings.validate_startup(config.system_config.host)
        return settings

    def validate_startup(self, server_host: str) -> None:
        """bridge 활성화 시 실제 서버 bind host와 secret 상태를 fail closed로 검증한다."""
        if not self.enabled:
            return

        host = (server_host or "").strip().lower()
        if host not in LOOPBACK_HOSTS:
            # 같은 Uvicorn 앱에 mount되므로 전체 서버가 외부에 열리면 bridge도 같이 노출된다.
            raise ControlBridgeConfigError(
                "control bridge requires loopback server host"
            )
        if not self.token:
            raise ControlBridgeConfigError("control bridge token is required")
        if not self.allowed_origin or not _is_exact_origin(self.allowed_origin):
            raise ControlBridgeConfigError("control bridge allowed_origin is invalid")
        if self.allowed_origin == "*":
            raise ControlBridgeConfigError("wildcard origin is not allowed")

    def require_enabled(self) -> None:
        """HTTP route가 bridge 비활성 상태를 안정적인 설정 오류로 변환할 수 있게 한다."""
        if not self.enabled:
            raise ControlBridgeConfigError("control bridge is disabled")

    def verify_token(self, candidate: str | None) -> bool:
        """Bearer token을 constant-time 비교로 검증한다."""
        if not self.token or candidate is None:
            return False
        return hmac.compare_digest(candidate, self.token)

    def allows_origin(self, origin: str | None) -> bool:
        """브라우저 CORS 요청에서 설정된 정확한 origin만 허용한다."""
        if not self.enabled or not self.allowed_origin or not origin:
            return False
        return origin == self.allowed_origin


def _is_exact_origin(value: str) -> bool:
    """wildcard나 path가 섞인 값을 origin 설정으로 쓰지 못하게 한다."""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        return False
    if not parsed.netloc:
        return False
    return not parsed.path.strip("/") and not parsed.params and not parsed.query

