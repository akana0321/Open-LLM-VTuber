"""Open-LLM-VTuber runtime control HTTP API router."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from loguru import logger
from pydantic import BaseModel, Field

from .errors import (
    CONTROL_APPLY_FAILED,
    CONTROL_BRIDGE_CONFIG_ERROR,
    CONTROL_SESSION_AMBIGUOUS,
    CONTROL_SESSION_BUSY,
    CONTROL_SESSION_NOT_FOUND,
    INVALID_CONTROL_TOKEN,
    INVALID_PRESET,
    ControlBridgeConfigError,
    InvalidPresetError,
)
from .operation_coordinator import RuntimeOperationCoordinator
from .preset_catalog import RuntimePresetCatalog
from .settings import ControlBridgeRuntimeSettings
from .switch_service import RuntimeConfigSwitchService
from .target_registry import RuntimeControlTarget, RuntimeControlTargetRegistry


class ApplyPresetRequest(BaseModel):
    """control bridge가 현재 target session에 적용할 preset 요청이다."""

    preset: str = Field(..., min_length=1)


def init_runtime_control_router(
    *,
    settings_provider: Callable[[], ControlBridgeRuntimeSettings],
    target_registry: RuntimeControlTargetRegistry,
    preset_catalog: RuntimePresetCatalog,
    switch_service: RuntimeConfigSwitchService,
    busy_checker: Callable[[str], bool],
    operation_coordinator: RuntimeOperationCoordinator,
) -> APIRouter:
    """runtime control bridge HTTP endpoint들을 생성한다."""
    router = APIRouter(prefix="/api/control/runtime")

    @router.get("/status")
    async def get_status(request: Request):
        """현재 제어 target 수와 적용 가능 상태를 반환한다."""
        _require_control_access(request, settings_provider())
        return _build_status(target_registry.snapshot(), busy_checker)

    @router.get("/presets")
    async def get_presets(request: Request):
        """characters 디렉터리의 안전한 preset metadata만 반환한다."""
        _require_control_access(request, settings_provider())
        return {
            "presets": [
                {
                    "name": preset.name,
                    "label": preset.label,
                    "model_hint": preset.model_hint,
                }
                for preset in preset_catalog.list_presets()
            ]
        }

    @router.post("/apply-preset")
    async def apply_preset(request_body: ApplyPresetRequest, request: Request):
        """현재 target session에 preset을 적용하고 UI 갱신 메시지를 전송한다."""
        _require_control_access(request, settings_provider())
        target = _resolve_single_target(target_registry.snapshot())
        try:
            safe_preset_name = preset_catalog.validate_preset_name(request_body.preset)
        except InvalidPresetError as exc:
            raise _http_error(status.HTTP_400_BAD_REQUEST, INVALID_PRESET) from exc

        reserved = await operation_coordinator.reserve_apply(
            client_uid=target.client_uid,
            is_busy=lambda: busy_checker(target.client_uid),
            mark_apply=lambda: target_registry.begin_apply(target),
        )
        if not reserved:
            _raise_control_error(status.HTTP_409_CONFLICT, CONTROL_SESSION_BUSY)

        try:
            await switch_service.apply(
                context=target.context,
                websocket=target.websocket,
                preset_name=safe_preset_name,
                notify_errors=False,
            )
            if not target_registry.is_current(target):
                raise RuntimeError("target disconnected during apply")
            target_registry.set_active_preset(target, safe_preset_name)
            return {
                "applied": True,
                "preset": safe_preset_name,
                "target_state": "ready",
            }
        except Exception as exc:
            logger.error(
                f"Runtime control apply failed for {safe_preset_name}: {type(exc).__name__}"
            )
            raise _http_error(
                status.HTTP_502_BAD_GATEWAY,
                CONTROL_APPLY_FAILED,
            ) from exc
        finally:
            target_registry.finish_apply(target)
            await operation_coordinator.finish_apply(target.client_uid)

    return router


def _require_control_access(
    request: Request,
    settings: ControlBridgeRuntimeSettings,
) -> None:
    try:
        settings.require_enabled()
    except ControlBridgeConfigError as exc:
        raise _http_error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            CONTROL_BRIDGE_CONFIG_ERROR,
        ) from exc

    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not settings.verify_token(token):
        raise _http_error(
            status.HTTP_401_UNAUTHORIZED,
            INVALID_CONTROL_TOKEN,
            headers={"WWW-Authenticate": "Bearer"},
        )


def _build_status(
    targets: list[RuntimeControlTarget],
    busy_checker: Callable[[str], bool],
) -> dict[str, Any]:
    if len(targets) == 0:
        return _status_payload(
            target_state="not_found",
            target_count=0,
            active_preset=None,
            can_apply=False,
            reason=CONTROL_SESSION_NOT_FOUND,
        )
    if len(targets) > 1:
        return _status_payload(
            target_state="ambiguous",
            target_count=len(targets),
            active_preset=None,
            can_apply=False,
            reason=CONTROL_SESSION_AMBIGUOUS,
        )

    target = targets[0]
    if _is_target_busy(target, busy_checker):
        return _status_payload(
            target_state="busy",
            target_count=1,
            active_preset=target.active_preset,
            can_apply=False,
            reason=CONTROL_SESSION_BUSY,
        )

    return _status_payload(
        target_state="ready",
        target_count=1,
        active_preset=target.active_preset,
        can_apply=True,
        reason=None,
    )


def _status_payload(
    *,
    target_state: str,
    target_count: int,
    active_preset: str | None,
    can_apply: bool,
    reason: str | None,
) -> dict[str, Any]:
    return {
        "target_state": target_state,
        "target_count": target_count,
        "active_preset": active_preset,
        "can_apply": can_apply,
        "reason": reason,
    }


def _resolve_single_target(
    targets: list[RuntimeControlTarget],
) -> RuntimeControlTarget:
    if len(targets) == 0:
        _raise_control_error(status.HTTP_409_CONFLICT, CONTROL_SESSION_NOT_FOUND)
    if len(targets) > 1:
        _raise_control_error(status.HTTP_409_CONFLICT, CONTROL_SESSION_AMBIGUOUS)
    return targets[0]


def _is_target_busy(
    target: RuntimeControlTarget,
    busy_checker: Callable[[str], bool],
) -> bool:
    return target.apply_in_progress or busy_checker(target.client_uid)


def _raise_control_error(status_code: int, code: str) -> None:
    raise _http_error(status_code, code)


def _http_error(
    status_code: int,
    code: str,
    headers: dict[str, str] | None = None,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code},
        headers=headers,
    )
