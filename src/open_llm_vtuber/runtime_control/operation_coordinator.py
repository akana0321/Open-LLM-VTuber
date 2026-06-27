"""client 단위 runtime 작업 예약 상태를 조율한다."""

from __future__ import annotations

from collections.abc import Callable
from threading import RLock


class RuntimeOperationCoordinator:
    """chat 시작과 preset apply가 같은 짧은 임계구역을 사용하게 한다."""

    def __init__(self) -> None:
        self._locks: dict[str, RLock] = {}
        self._lock_guard = RLock()
        self._chat_starting_clients: set[str] = set()
        self._applying_clients: set[str] = set()

    async def reserve_chat_start(self, client_uid: str) -> bool:
        """preset apply 예약 중이면 새 chat 시작을 fail closed 한다."""
        lock = self._lock_for(client_uid)
        with lock:
            if client_uid in self._applying_clients:
                return False
            # task 객체가 current_conversation_tasks에 들어가기 전의 짧은 틈을 apply가 통과하지 못하게 막는다.
            self._chat_starting_clients.add(client_uid)
            return True

    async def finish_chat_start(self, client_uid: str) -> None:
        """chat task 생성 실패/성공과 관계없이 시작 예약 상태를 정리한다."""
        lock = self._lock_for(client_uid)
        with lock:
            self._chat_starting_clients.discard(client_uid)

    async def reserve_apply(
        self,
        *,
        client_uid: str,
        is_busy: Callable[[], bool],
        mark_apply: Callable[[], bool],
    ) -> bool:
        """busy 재확인과 apply-in-progress 표시를 하나의 client lock 안에서 처리한다."""
        lock = self._lock_for(client_uid)
        with lock:
            if client_uid in self._applying_clients:
                return False
            if client_uid in self._chat_starting_clients:
                return False
            if is_busy():
                return False
            if not mark_apply():
                return False
            self._applying_clients.add(client_uid)
            return True

    async def finish_apply(self, client_uid: str) -> None:
        """preset apply 실패, 성공, cancellation 뒤 예약 상태가 남지 않도록 정리한다."""
        lock = self._lock_for(client_uid)
        with lock:
            self._applying_clients.discard(client_uid)

    async def cleanup_client(self, client_uid: str) -> None:
        """disconnect 이후 해당 client의 임시 예약 상태를 모두 제거한다."""
        lock = self._lock_for(client_uid)
        with lock:
            self._chat_starting_clients.discard(client_uid)
            self._applying_clients.discard(client_uid)

    def is_apply_reserved(self, client_uid: str) -> bool:
        """status 계산에서 apply 예약 상태를 확인한다."""
        return client_uid in self._applying_clients

    def _lock_for(self, client_uid: str) -> RLock:
        with self._lock_guard:
            lock = self._locks.get(client_uid)
            if lock is None:
                lock = RLock()
                self._locks[client_uid] = lock
            return lock
