import asyncio

from src.open_llm_vtuber.runtime_control.operation_coordinator import (
    RuntimeOperationCoordinator,
)


def test_apply_reservation_blocks_chat_start():
    coordinator = RuntimeOperationCoordinator()

    reserved = asyncio.run(
        coordinator.reserve_apply(
            client_uid="client",
            is_busy=lambda: False,
            mark_apply=lambda: True,
        )
    )

    assert reserved is True
    assert asyncio.run(coordinator.reserve_chat_start("client")) is False


def test_cleanup_releases_apply_reservation_after_disconnect():
    coordinator = RuntimeOperationCoordinator()

    asyncio.run(
        coordinator.reserve_apply(
            client_uid="client",
            is_busy=lambda: False,
            mark_apply=lambda: True,
        )
    )
    asyncio.run(coordinator.cleanup_client("client"))

    assert asyncio.run(coordinator.reserve_chat_start("client")) is True


def test_apply_reservation_checks_busy_inside_boundary():
    coordinator = RuntimeOperationCoordinator()

    reserved = asyncio.run(
        coordinator.reserve_apply(
            client_uid="client",
            is_busy=lambda: True,
            mark_apply=lambda: True,
        )
    )

    assert reserved is False

