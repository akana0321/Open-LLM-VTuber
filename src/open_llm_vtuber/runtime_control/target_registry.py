"""현재 제어 가능한 VTuber UI WebSocket target을 관리한다."""

from __future__ import annotations

import time
import secrets
from dataclasses import dataclass
from threading import RLock
from typing import Any


@dataclass
class RuntimeControlTarget:
    """제어 브리지가 preset을 적용할 수 있는 실제 UI WebSocket 세션이다."""

    client_uid: str
    websocket: Any
    context: Any
    session_id: str
    generation: str
    active_preset: str
    registered_at: float
    apply_in_progress: bool = False


@dataclass(frozen=True)
class RuntimeControlHandshakeTicket:
    """backend-served UI가 target 등록에 사용할 짧은 수명의 opaque ticket이다."""

    session_id: str
    registration_token: str
    ui_origin: str


class RuntimeControlTargetRegistry:
    """명시 handshake를 보낸 UI 세션만 제어 대상으로 보관한다."""

    def __init__(self, handshake_ttl_seconds: float = 3600.0) -> None:
        self._targets_by_client_uid: dict[str, RuntimeControlTarget] = {}
        self._handshake_tokens_by_session_id: dict[str, tuple[str, str, float]] = {}
        self._handshake_ttl_seconds = handshake_ttl_seconds
        self._lock = RLock()

    def issue_handshake_ticket(self, *, ui_origin: str) -> RuntimeControlHandshakeTicket:
        """backend-served HTML 응답마다 target 등록용 opaque ticket을 발급한다."""
        session_id = secrets.token_urlsafe(18)
        registration_token = secrets.token_urlsafe(24)
        with self._lock:
            self._handshake_tokens_by_session_id[session_id] = (
                registration_token,
                ui_origin,
                time.time(),
            )
        return RuntimeControlHandshakeTicket(
            session_id=session_id,
            registration_token=registration_token,
            ui_origin=ui_origin,
        )

    def is_valid_handshake_ticket(
        self,
        *,
        session_id: str,
        registration_token: str,
        websocket_origin: str | None,
    ) -> bool:
        """임의 WebSocket client가 target을 자칭하지 못하도록 server-issued ticket을 검증한다."""
        if not websocket_origin:
            return False
        with self._lock:
            self._prune_expired_handshake_tickets()
            ticket = self._handshake_tokens_by_session_id.get(session_id)
            if not ticket:
                return False
            expected_token, expected_origin, _issued_at = ticket
            return secrets.compare_digest(
                expected_token, registration_token
            ) and secrets.compare_digest(expected_origin, websocket_origin)

    def register(
        self,
        *,
        client_uid: str,
        websocket: Any,
        context: Any,
        session_id: str,
        generation: str,
        active_preset: str = "conf.yaml",
    ) -> RuntimeControlTarget:
        """같은 browser session의 재연결은 새 generation으로 교체하고 중복 등록은 무해하게 처리한다."""
        with self._lock:
            existing = self._targets_by_client_uid.get(client_uid)
            if (
                existing
                and existing.session_id == session_id
                and existing.generation == generation
            ):
                existing.websocket = websocket
                existing.context = context
                existing.active_preset = active_preset or existing.active_preset
                return existing

            # 재연결 중에는 이전 WebSocket disconnect가 늦게 도착할 수 있어 같은 session을 먼저 정리한다.
            for stale_uid, target in list(self._targets_by_client_uid.items()):
                if target.session_id == session_id and stale_uid != client_uid:
                    self._targets_by_client_uid.pop(stale_uid, None)

            target = RuntimeControlTarget(
                client_uid=client_uid,
                websocket=websocket,
                context=context,
                session_id=session_id,
                generation=generation,
                active_preset=active_preset,
                registered_at=time.time(),
            )
            self._targets_by_client_uid[client_uid] = target
            return target

    def unregister(self, client_uid: str) -> None:
        """WebSocket disconnect 시 해당 client의 제어 target을 즉시 제거한다."""
        with self._lock:
            self._targets_by_client_uid.pop(client_uid, None)

    def snapshot(self) -> list[RuntimeControlTarget]:
        """HTTP status 판단에 사용할 현재 target 목록을 복사해 반환한다."""
        with self._lock:
            return list(self._targets_by_client_uid.values())

    def get_single_target(self) -> RuntimeControlTarget | None:
        """target이 정확히 하나일 때만 반환한다."""
        targets = self.snapshot()
        if len(targets) != 1:
            return None
        return targets[0]

    def begin_apply(self, target: RuntimeControlTarget) -> bool:
        """동일 target에 preset 적용이 겹치지 않도록 원자적으로 점유한다."""
        with self._lock:
            current = self._targets_by_client_uid.get(target.client_uid)
            if current is not target or current.apply_in_progress:
                return False
            current.apply_in_progress = True
            return True

    def finish_apply(self, target: RuntimeControlTarget) -> None:
        """preset 적용 실패나 disconnect 이후에도 busy 상태가 남지 않게 해제한다."""
        with self._lock:
            current = self._targets_by_client_uid.get(target.client_uid)
            if current is target:
                current.apply_in_progress = False

    def is_current(self, target: RuntimeControlTarget) -> bool:
        """작업 도중 disconnect/reconnect로 다른 target이 된 경우 성공 처리하지 않기 위해 확인한다."""
        with self._lock:
            return self._targets_by_client_uid.get(target.client_uid) is target

    def set_active_preset(self, target: RuntimeControlTarget, preset_name: str) -> None:
        """성공한 switch 이후 status 응답에 안전한 basename만 남긴다."""
        with self._lock:
            current = self._targets_by_client_uid.get(target.client_uid)
            if current is target:
                current.active_preset = preset_name

    def set_active_preset_for_client(self, client_uid: str, preset_name: str) -> None:
        """기존 UI switch 경로에서 해당 client target만 갱신한다."""
        with self._lock:
            target = self._targets_by_client_uid.get(client_uid)
            if target:
                target.active_preset = preset_name

    def _prune_expired_handshake_tickets(self) -> None:
        now = time.time()
        for session_id, (_token, _origin, issued_at) in list(
            self._handshake_tokens_by_session_id.items()
        ):
            if now - issued_at > self._handshake_ttl_seconds:
                self._handshake_tokens_by_session_id.pop(session_id, None)
