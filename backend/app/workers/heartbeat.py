"""Wall-clock lease heartbeat for long external worker processing (v0.5).

A background asyncio task renews the MySQL job lease on a fixed time interval
(`lease_seconds / 4`, i.e. safely below the `lease / 3` contract limit) instead
of relying on batch boundaries. The heartbeat runs during parsing, Embedding
and Qdrant calls alike. Any renewal failure, owner/fence loss or task change
marks the lease as lost so the handler stops starting new batches and the
worker's final re-lock cannot write success.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


class LeaseHeartbeat:
    def __init__(
        self,
        renew: Callable[[], Awaitable[bool]],
        interval_seconds: float,
    ) -> None:
        self._renew = renew
        self._interval = max(0.01, float(interval_seconds))
        self._lost = False
        self._task: asyncio.Task[None] | None = None

    @property
    def lost(self) -> bool:
        """True once renewal failed or the lease is no longer owned."""
        return self._lost

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="lease-heartbeat")

    async def _run(self) -> None:
        try:
            while True:
                await asyncio.sleep(self._interval)
                try:
                    ok = await self._renew()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # 心跳自身异常：安全收敛为丢失
                    logger.warning(
                        "lease heartbeat renew error: exception_type=%s",
                        type(exc).__name__,
                    )
                    self._lost = True
                    return
                if not ok:
                    self._lost = True
                    return
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 防御：睡眠/调度异常不泄漏、不遗留任务
            logger.warning(
                "lease heartbeat failed: exception_type=%s", type(exc).__name__
            )
            self._lost = True

    async def stop(self) -> None:
        """Cancel the heartbeat and wait for it to exit (no leaked tasks)."""
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:  # 心跳终止阶段异常已在上层收敛，这里只确保退出
            pass
