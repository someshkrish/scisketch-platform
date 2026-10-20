"""The shared browser pool: one browser for the app's lifetime, memory-aware admission, a bounded wait for callers with a person waiting."""
import asyncio

import pytest

from app.services.rendering.browser_pool import BrowserPool, MemoryGauge, RendererBusy, bounded_queue_wait


class FakeContext:
    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self):
        self.connected = True
        self.closed = False
        self.contexts: list[FakeContext] = []

    def is_connected(self):
        return self.connected

    async def new_context(self, **_):
        ctx = FakeContext()
        self.contexts.append(ctx)
        return ctx

    async def close(self):
        self.closed = True
        self.connected = False


class FakeGauge:
    def __init__(self, free=None, fraction=0.1):
        self.free, self.fraction = free, fraction

    def available_mb(self):
        return self.free

    def used_fraction(self):
        return self.fraction


def make_pool(gauge=None, **kw):
    launched: list[FakeBrowser] = []

    async def launcher():
        b = FakeBrowser()
        launched.append(b)
        return b, None

    return BrowserPool(gauge=gauge or FakeGauge(), launcher=launcher, **kw), launched


async def hold(pool, seconds, log=None, name=""):
    async with pool.lease() as lease:
        await lease.new_context()
        if log is not None:
            log.append(f"start {name}")
        await asyncio.sleep(seconds)
        if log is not None:
            log.append(f"end {name}")


def test_one_browser_is_launched_once_and_reused_across_tasks():
    async def main():
        pool, launched = make_pool()
        await pool.start()
        await hold(pool, 0)
        await hold(pool, 0)
        assert len(launched) == 1
        # each task's context was closed, the browser was not
        assert all(c.closed for c in launched[0].contexts) and not launched[0].closed
        await pool.stop()
        assert launched[0].closed

    asyncio.run(main())


def test_stop_is_a_no_op_when_never_started():
    asyncio.run(make_pool()[0].stop())


def test_lease_launches_on_demand_if_startup_never_ran():
    async def main():
        pool, launched = make_pool()
        await hold(pool, 0)
        assert len(launched) == 1

    asyncio.run(main())


def test_a_dead_browser_is_replaced():
    async def main():
        pool, launched = make_pool()
        await hold(pool, 0)
        launched[0].connected = False
        await hold(pool, 0)
        assert len(launched) == 2 and launched[0].closed

    asyncio.run(main())


def test_never_more_than_max_tasks_even_with_plenty_of_memory():
    async def main():
        pool, _ = make_pool(gauge=FakeGauge(free=10_000), max_tasks=2)
        running = peak = 0

        async def task():
            nonlocal running, peak
            async with pool.lease():
                running += 1
                peak = max(peak, running)
                await asyncio.sleep(0.05)
                running -= 1

        await asyncio.gather(*[task() for _ in range(6)])
        return peak

    assert asyncio.run(main()) == 2


def test_low_memory_means_one_at_a_time_but_everything_still_finishes():
    async def main():
        pool, _ = make_pool(gauge=FakeGauge(free=10), max_tasks=3, task_memory_mb=250)
        log: list = []
        await asyncio.gather(*[hold(pool, 0.05, log, str(i)) for i in range(3)])
        return log

    log = asyncio.run(main())
    # strictly serial: each start is followed by its own end
    assert [e.split()[0] for e in log] == ["start", "end"] * 3


def test_an_idle_service_always_admits_one_task_even_with_no_free_memory():
    async def main():
        pool, _ = make_pool(gauge=FakeGauge(free=0))
        await asyncio.wait_for(hold(pool, 0), timeout=1)

    asyncio.run(main())


def test_waiting_task_is_admitted_once_memory_frees_up():
    async def main():
        gauge = FakeGauge(free=10)
        pool, _ = make_pool(gauge=gauge, max_tasks=3, task_memory_mb=250)
        first = asyncio.create_task(hold(pool, 0.3))
        await asyncio.sleep(0.05)
        second = asyncio.create_task(hold(pool, 0))
        await asyncio.sleep(0.1)
        assert not second.done()
        gauge.free = 1000  # memory came back
        await asyncio.wait_for(second, timeout=2)
        await first

    asyncio.run(main())


def test_caller_with_a_person_waiting_gets_busy_instead_of_hanging():
    async def main():
        pool, _ = make_pool(gauge=FakeGauge(free=10), max_tasks=3, task_memory_mb=250)
        holder = asyncio.create_task(hold(pool, 0.6))
        await asyncio.sleep(0.05)
        with bounded_queue_wait(0.15):
            with pytest.raises(RendererBusy):
                await hold(pool, 0)
        await holder
        await hold(pool, 0)  # capacity was not leaked by the refused request

    asyncio.run(main())


def test_capacity_is_released_when_a_task_fails():
    async def main():
        pool, _ = make_pool(max_tasks=1)
        with pytest.raises(RuntimeError):
            async with pool.lease():
                raise RuntimeError("crash")
        await asyncio.wait_for(hold(pool, 0), timeout=1)

    asyncio.run(main())


def test_idle_browser_is_restarted_after_enough_tasks():
    async def main():
        pool, launched = make_pool(recycle_after_tasks=2)
        await hold(pool, 0)
        assert len(launched) == 1
        await hold(pool, 0)  # second task finished while idle -> recycle
        await hold(pool, 0)
        assert len(launched) == 2 and launched[0].closed

    asyncio.run(main())


def test_idle_browser_is_restarted_when_memory_use_stays_too_high_after_several_tasks():
    async def main():
        pool, launched = make_pool(gauge=FakeGauge(fraction=0.95), recycle_above_fraction=0.8)
        for _ in range(12):
            await hold(pool, 0)
        assert len(launched) == 2 and launched[0].closed

    asyncio.run(main())


def test_high_baseline_memory_does_not_restart_the_browser_after_every_task():
    async def main():
        pool, launched = make_pool(gauge=FakeGauge(fraction=0.95), recycle_above_fraction=0.8)
        for _ in range(5):
            await hold(pool, 0)
        assert len(launched) == 1

    asyncio.run(main())


def test_memory_gauge_reads_cgroup_v2_and_excludes_reclaimable_cache(tmp_path):
    (tmp_path / "memory.max").write_text(str(512 * 1024 * 1024))
    (tmp_path / "memory.current").write_text(str(300 * 1024 * 1024))
    (tmp_path / "memory.stat").write_text(f"anon 1\ninactive_file {100 * 1024 * 1024}\n")
    gauge = MemoryGauge(cgroup_root=str(tmp_path), meminfo=str(tmp_path / "none"))
    used, limit = gauge.read()
    assert (round(used), round(limit)) == (200, 512)
    assert round(gauge.available_mb()) == 312


def test_memory_gauge_falls_back_to_meminfo_then_to_unknown(tmp_path):
    (tmp_path / "meminfo").write_text("MemTotal: 1048576 kB\nMemAvailable: 524288 kB\n")
    gauge = MemoryGauge(cgroup_root=str(tmp_path / "nope"), meminfo=str(tmp_path / "meminfo"))
    assert round(gauge.available_mb()) == 512
    assert MemoryGauge(cgroup_root=str(tmp_path / "nope"), meminfo=str(tmp_path / "nope")).available_mb() is None


def test_task_contexts_are_isolated_by_default_and_cannot_load_saved_storage():
    async def main():
        pool, launched = make_pool()
        captured = {}

        async with pool.lease() as lease:
            browser = launched[0]
            original = browser.new_context

            async def spy(**kw):
                captured.update(kw)
                return await original(**kw)

            browser.new_context = spy
            await lease.new_context(viewport={"width": 1})
            with pytest.raises(ValueError):
                await lease.new_context(storage_state="saved.json")
        return captured

    captured = asyncio.run(main())
    assert captured["service_workers"] == "block" and captured["accept_downloads"] is False


def test_real_chromium_contexts_share_no_browser_storage():
    """Against a real browser: what one task stores is invisible to the next task, and to a concurrent one."""
    from app.services.rendering.browser_pool import BrowserPool as RealPool

    async def main():
        pool = RealPool(max_tasks=2)
        try:
            await pool.start()
        except Exception as exc:  # noqa: BLE001 - no Chromium installed here
            pytest.skip(f"Chromium unavailable: {exc}")
        seen = []

        async def task(write: bool):
            async with pool.lease() as lease:
                ctx = await lease.new_context()
                page = await ctx.new_page()
                await page.route("**/*", lambda route: route.fulfill(body="<html></html>", content_type="text/html"))
                await page.goto("http://example.test/")
                if write:
                    await page.evaluate("() => { localStorage.setItem('k','secret'); document.cookie='c=1'; sessionStorage.setItem('s','1'); }")
                    await asyncio.sleep(0.3)  # keep it open while the reader runs
                else:
                    seen.append(await page.evaluate("() => [localStorage.getItem('k'), document.cookie, sessionStorage.getItem('s')]"))

        writer = asyncio.create_task(task(True))
        await asyncio.sleep(0.15)
        await task(False)  # concurrent
        await writer
        await task(False)  # after the writer's context is closed
        await pool.stop()
        return seen

    seen = asyncio.run(main())
    assert seen == [[None, "", None], [None, "", None]]
