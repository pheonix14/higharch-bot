import asyncio
import threading
import time

import pytest

import taskq


@pytest.mark.asyncio
async def test_enqueue_keyed_serializes_same_key_and_runs_different_keys_concurrently():
    q = taskq.AsyncTaskQueue(max_workers=4, cpu_workers=2)
    same_key_events = []

    async def same_job(label: str):
        same_key_events.append(f"start:{label}")
        await asyncio.sleep(0.03)
        same_key_events.append(f"end:{label}")
        return label

    r1, r2 = await asyncio.gather(
        q.enqueue_keyed("guild:1", lambda: same_job("a")),
        q.enqueue_keyed("guild:1", lambda: same_job("b")),
    )
    assert (r1, r2) == ("a", "b")
    assert same_key_events == ["start:a", "end:a", "start:b", "end:b"]

    # Distinct keys run in parallel (~0.04s total instead of >=0.08s)
    async def distinct_job():
        await asyncio.sleep(0.04)
        return "ok"

    t0 = time.monotonic()
    results = await asyncio.gather(
        q.enqueue_keyed("guild:10", distinct_job),
        q.enqueue_keyed("guild:20", distinct_job),
        q.enqueue_keyed("guild:30", distinct_job),
    )
    elapsed = time.monotonic() - t0
    assert results == ["ok", "ok", "ok"]
    assert elapsed < 0.09
    await q.stop()


@pytest.mark.asyncio
async def test_run_cpu_offloads_off_event_loop():
    q = taskq.AsyncTaskQueue(max_workers=2, cpu_workers=2)
    main_thread_id = threading.get_ident()

    def heavy_work(x: int) -> tuple[int, int]:
        return x * 2, threading.get_ident()

    val, worker_tid = await q.run_cpu(heavy_work, 21)
    assert val == 42
    assert worker_tid != main_thread_id
    await q.stop()
