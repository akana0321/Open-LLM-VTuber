"""런타임 제어 브리지의 안정적인 오류 코드를 정의한다."""

from __future__ import annotations


INVALID_CONTROL_TOKEN = "invalid_control_token"
CONTROL_BRIDGE_CONFIG_ERROR = "control_bridge_config_error"
CONTROL_SESSION_NOT_FOUND = "control_session_not_found"
CONTROL_SESSION_AMBIGUOUS = "control_session_ambiguous"
CONTROL_SESSION_BUSY = "control_session_busy"
INVALID_PRESET = "invalid_preset"
CONTROL_APPLY_FAILED = "control_apply_failed"


class ControlBridgeConfigError(RuntimeError):
    """제어 브리지가 안전하게 동작할 수 없는 설정일 때 발생한다."""


class InvalidPresetError(ValueError):
    """요청한 character preset이 허용된 로컬 preset이 아닐 때 발생한다."""

