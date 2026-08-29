"""Wall-clock lease heartbeat tests (v0.5 §10.3): deterministic, short intervals.

These tests use injected tiny heartbeat intervals, events and controlled
doubles — they never wait real lease durations.
"""

import asyncio

from app.workers.heartbeat import LeaseHeartbeat


def _pending_heartbeats() -> set[asyncio.Task]:
    return {t for t in asyncio.all_tasks() if t.get_name() == "lease-heartbeat"}


class TestLeaseHeartbeatUnit:
    async def test_renews_on_wall_clock_interval(self):
        renew_count = 0

        async def renew() -> bool:
            nonlocal renew_count
            renew_count += 1
            return True

        heartbeat = LeaseHeartbeat(renew, interval_seconds=0.01)
        await heartbeat.start()
        for _ in range(200):
            if renew_count >= 2:
                break
            await asyncio.sleep(0.01)
        assert renew_count >= 2  # 时间驱动：与批次/完成无关
        await heartbeat.stop()
        assert heartbeat.lost is False

    async def test_renew_false_marks_lost(self):
        async def renew() -> bool:
            return False

        heartbeat = LeaseHeartbeat(renew, interval_seconds=0.01)
        await heartbeat.start()
        for _ in range(200):
            if heartbeat.lost:
                break
            await asyncio.sleep(0.01)
        assert heartbeat.lost is True
        await heartbeat.stop()

    async def test_renew_exception_marks_lost_without_leak(self):
        async def renew() -> bool:
            raise RuntimeError("secret heartbeat detail")

        heartbeat = LeaseHeartbeat(renew, interval_seconds=0.01)
        await heartbeat.start()
        for _ in range(200):
            if heartbeat.lost:
                break
            await asyncio.sleep(0.01)
        assert heartbeat.lost is True
        await heartbeat.stop()
        assert not _pending_heartbeats()

    async def test_stop_cancels_and_waits(self):
        renew_count = 0

        async def renew() -> bool:
            nonlocal renew_count
            renew_count += 1
            return True

        heartbeat = LeaseHeartbeat(renew, interval_seconds=0.01)
        await heartbeat.start()
        await asyncio.sleep(0.03)
        assert renew_count >= 1
        await heartbeat.stop()
        assert not _pending_heartbeats()
        # stop 幂等
        await heartbeat.stop()

    async def test_stop_while_renew_pending(self):
        """stop 在续租进行中调用：取消并等待退出，不遗留任务。"""
        gate = asyncio.Event()

        async def renew() -> bool:
            await gate.wait()
            return True

        heartbeat = LeaseHeartbeat(renew, interval_seconds=0.01)
        await heartbeat.start()
        await asyncio.sleep(0.02)  # 让心跳进入挂起的 renew
        await heartbeat.stop()
        gate.set()
        await asyncio.sleep(0.02)
        assert not _pending_heartbeats()

    async def test_no_heartbeat_when_stopped_before_start(self):
        heartbeat = LeaseHeartbeat(lambda: _true(), interval_seconds=0.01)
        await heartbeat.stop()
        assert not _pending_heartbeats()


async def _true() -> bool:
    return True
