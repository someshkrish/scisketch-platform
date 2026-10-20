"""One shared headless Chromium for the whole service, with memory-aware admission of the work that uses it.

Why: every render used to start its own Chromium (slow, and several at once overran small hosts such as Render's free 512 MB
instance, so the kernel killed the worker and Spring saw a 502). Now the browser starts with the app (see `app.main` lifespan),
lives until shutdown, and each task only gets its own *context* (a private window: its own storage, cache and cookies) and page,
closed when the task ends. Nothing a task loads (a sketch's scene graph lives in the page) outlives it.

How many tasks may use the browser at once is decided by memory, not a fixed number:
  * a task is admitted when fewer than `max_tasks` are running AND the container has at least `task_memory_mb` free;
  * a task that finds nothing running is always admitted, so a tight host can never starve (it just runs one at a time);
  * a task that cannot be admitted waits. Callers with a person waiting on the HTTP response set `bounded_queue_wait` and get
    `RendererBusy` (HTTP 503) after that long; background jobs (exports, thumbnails) queue as long as it takes.
Free memory is read from the container's cgroup (the limit that actually kills the process), falling back to /proc/meminfo, and is
unknown (no memory gate, only `max_tasks`) on other systems such as a developer's Mac.

The browser is restarted when idle after `recycle_after_tasks` tasks or when the container's memory use is above
`recycle_above_fraction` of its limit, to shed what a long-lived Chromium accumulates, and relaunched if it ever dies.
Run ONE uvicorn worker per container: each worker would start its own browser and apply its own limits.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import os
import time
from pathlib import Path
from typing import Any, AsyncIterator

from playwright.async_api import async_playwright

logger = logging.getLogger("scisketch_platform.rendering.browser_pool")

# Docker gives containers a 64 MB /dev/shm by default; Chromium rasterizing a busy slide overruns it and the page dies with
# "Target crashed". Backing shared memory with /tmp instead avoids that. --expose-gc lets the export page flush Konva canvases.
CHROMIUM_ARGS = ["--disable-dev-shm-usage", "--js-flags=--expose-gc"]
# Extra flags (space separated) for tuning memory on a given host without a code change, e.g. CHROMIUM_EXTRA_ARGS="--disable-gpu".
CHROMIUM_EXTRA_ARGS = os.getenv("CHROMIUM_EXTRA_ARGS", "").split()

_MB = 1024 * 1024
# How often a waiting task re-checks memory (it also wakes the moment another task finishes).
_POLL_SECONDS = 0.5
# A memory-triggered restart needs at least this many tasks since the last launch (see BrowserPool._maybe_recycle).
_MIN_TASKS_BEFORE_MEMORY_RECYCLE = 10


class RendererBusy(Exception):
    """No browser capacity became available within the caller's allowed wait; mapped to 503 by the routers."""


_queue_wait: contextvars.ContextVar[float | None] = contextvars.ContextVar("browser_queue_wait", default=None)


@contextlib.contextmanager
def bounded_queue_wait(seconds: float | None = None):
    """Inside this block, a browser task that cannot be admitted within `seconds` raises RendererBusy instead of waiting on.

    Use it where a person is waiting on the HTTP response (slide render / measure, protein render)."""
    if seconds is None:
        from app.config import get_settings

        seconds = float(get_settings().BROWSER_QUEUE_WAIT_SECONDS)
    token = _queue_wait.set(seconds)
    try:
        yield
    finally:
        _queue_wait.reset(token)


class MemoryGauge:
    """Free memory of the container this process runs in (cgroup v2, then v1, then /proc/meminfo); None where it cannot be read."""

    def __init__(self, cgroup_root: str = "/sys/fs/cgroup", meminfo: str = "/proc/meminfo") -> None:
        self._root = Path(cgroup_root)
        self._meminfo = Path(meminfo)

    @staticmethod
    def _int(path: Path) -> int | None:
        try:
            text = path.read_text().strip()
            return None if text == "max" else int(text)
        except (OSError, ValueError):
            return None

    @staticmethod
    def _stat(path: Path, key: str) -> int:
        try:
            for line in path.read_text().splitlines():
                name, _, value = line.partition(" ")
                if name == key:
                    return int(value)
        except (OSError, ValueError):
            pass
        return 0

    def read(self) -> tuple[float, float] | None:
        """(used_mb, limit_mb) where used excludes reclaimable file cache (what the kernel counts before it kills), or None."""
        limit = self._int(self._root / "memory.max")  # cgroup v2
        if limit is not None:
            used = self._int(self._root / "memory.current")
            if used is not None:
                used -= self._stat(self._root / "memory.stat", "inactive_file")
                return max(used, 0) / _MB, limit / _MB
        v1 = self._root / "memory"  # cgroup v1
        limit = self._int(v1 / "memory.limit_in_bytes")
        if limit is not None and limit < 1 << 60:  # v1 reports a huge number for "no limit"
            used = self._int(v1 / "memory.usage_in_bytes")
            if used is not None:
                used -= self._stat(v1 / "memory.stat", "total_inactive_file")
                return max(used, 0) / _MB, limit / _MB
        try:  # the host's own memory: no container limit
            values = {line.split(":")[0]: int(line.split()[1]) for line in self._meminfo.read_text().splitlines() if ":" in line}
            total, available = values["MemTotal"] * 1024, values["MemAvailable"] * 1024
            return (total - available) / _MB, total / _MB
        except (OSError, ValueError, KeyError, IndexError):
            return None

    def available_mb(self) -> float | None:
        snap = self.read()
        return None if snap is None else snap[1] - snap[0]

    def used_fraction(self) -> float | None:
        snap = self.read()
        return None if snap is None or snap[1] <= 0 else snap[0] / snap[1]


class BrowserLease:
    """What a task holds while it uses the shared browser: it can open contexts, and closing it closes just those contexts."""

    def __init__(self, browser: Any) -> None:
        self._browser = browser
        self._contexts: list[Any] = []

    async def new_context(self, **kwargs: Any) -> Any:
        """A fresh, isolated context: its own in-memory cookies, localStorage, IndexedDB and cache, discarded when it closes.

        Nothing is shared with other tasks and nothing is written to disk (the browser has no persistent profile). Callers cannot
        load saved storage into it, and service workers (which keep their own caches) and downloads are off."""
        if "storage_state" in kwargs:
            raise ValueError("Task contexts must not load saved browser storage")
        kwargs.setdefault("service_workers", "block")
        kwargs.setdefault("accept_downloads", False)
        context = await self._browser.new_context(**kwargs)
        self._contexts.append(context)
        return context

    async def close(self) -> None:
        contexts, self._contexts = self._contexts, []
        for context in contexts:
            try:
                await context.close()
            except Exception as exc:  # noqa: BLE001 - the browser may already be gone
                logger.warning("Failed to close browser context: %s", exc)


class BrowserPool:
    def __init__(
        self,
        *,
        max_tasks: int = 3,
        task_memory_mb: float = 250,
        recycle_after_tasks: int = 200,
        recycle_above_fraction: float = 0.8,
        gauge: MemoryGauge | None = None,
        launcher: Any = None,
    ) -> None:
        self._max_tasks = max(1, max_tasks)
        self._task_memory_mb = task_memory_mb
        self._recycle_after_tasks = recycle_after_tasks
        self._recycle_above_fraction = recycle_above_fraction
        self._gauge = gauge or MemoryGauge()
        self._launcher = launcher or _playwright_launcher
        self._cond = asyncio.Condition()
        self._launch_lock = asyncio.Lock()
        self._stop: Any = None  # closes whatever the launcher returned
        self._browser: Any = None
        self._active = 0
        self._waiting = 0
        self._tasks_since_launch = 0

    # ── lifecycle ───────────────────────────────────────────────────────
    async def start(self) -> None:
        """Launch the browser now (app startup). Safe to call again; `lease()` also launches on demand if this never ran or failed."""
        await self._ensure_browser()

    async def stop(self) -> None:
        """Close the browser (app shutdown). Safe when it never started."""
        async with self._launch_lock:
            await self._close_browser()

    async def _ensure_browser(self) -> Any:
        async with self._launch_lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
            if self._browser is not None:
                logger.warning("The shared Chromium is gone; launching a new one")
                await self._close_browser()
            started = time.monotonic()
            self._browser, self._stop = await self._launcher()
            self._tasks_since_launch = 0
            logger.info("Chromium started in %.1fs (up to %d tasks, %.0f MB each)", time.monotonic() - started, self._max_tasks, self._task_memory_mb)
            return self._browser

    async def _close_browser(self) -> None:
        browser, stop, self._browser, self._stop = self._browser, self._stop, None, None
        for closer in (getattr(browser, "close", None), stop):
            if closer is None:
                continue
            try:
                await closer()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error while closing Chromium: %s", exc)

    # ── admission ───────────────────────────────────────────────────────
    def _can_admit(self) -> bool:
        if self._active == 0:
            return True  # never starve: an idle service always runs one task, however tight memory looks
        if self._active >= self._max_tasks:
            return False
        free = self._gauge.available_mb()
        return free is None or free >= self._task_memory_mb

    async def _admit(self) -> None:
        wait = _queue_wait.get()
        deadline = None if wait is None else time.monotonic() + wait
        self._waiting += 1
        try:
            async with self._cond:
                logged = False
                while not self._can_admit():
                    if not logged:
                        logger.info("Browser task queued: %d running, %d waiting, %s MB free", self._active, self._waiting, _fmt(self._gauge.available_mb()))
                        logged = True
                    remaining = None if deadline is None else deadline - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        raise RendererBusy(f"no browser capacity after {wait:g}s ({self._active} running, {self._waiting - 1} others waiting)")
                    try:
                        await asyncio.wait_for(self._cond.wait(), timeout=_POLL_SECONDS if remaining is None else min(_POLL_SECONDS, remaining))
                    except asyncio.TimeoutError:
                        pass  # re-check memory
                self._active += 1  # claimed under the lock so two waiters cannot both take the last slot
        finally:
            self._waiting -= 1

    async def _release(self) -> None:
        async with self._cond:
            self._active -= 1
            self._tasks_since_launch += 1
            self._cond.notify_all()
        await self._maybe_recycle()

    async def _maybe_recycle(self) -> None:
        if self._active != 0 or self._browser is None:
            return
        fraction = self._gauge.used_fraction()
        too_many_tasks = self._tasks_since_launch >= self._recycle_after_tasks
        # Memory alone only counts after a few tasks: on a small host the baseline (app + idle browser) can already sit above the
        # threshold, and restarting after every single task would just pay the 5-10 s launch each time for nothing.
        too_much_memory = fraction is not None and fraction > self._recycle_above_fraction and self._tasks_since_launch >= _MIN_TASKS_BEFORE_MEMORY_RECYCLE
        if not (too_many_tasks or too_much_memory):
            return
        async with self._launch_lock:
            if self._active != 0:  # a task arrived while we waited for the lock
                return
            logger.info("Restarting Chromium (%d tasks, memory %s of limit)", self._tasks_since_launch, "unknown" if fraction is None else f"{fraction:.0%}")
            await self._close_browser()  # the next lease launches a fresh one

    @contextlib.asynccontextmanager
    async def lease(self) -> AsyncIterator[BrowserLease]:
        """Wait for capacity (see module doc), then hold it while the task uses the shared browser."""
        await self._admit()
        try:
            browser = await self._ensure_browser()
            lease = BrowserLease(browser)
            try:
                yield lease
            finally:
                await lease.close()
        finally:
            await self._release()


def _fmt(value: float | None) -> str:
    return "?" if value is None else f"{value:.0f}"


async def _playwright_launcher() -> tuple[Any, Any]:
    pw = await async_playwright().start()
    try:
        browser = await pw.chromium.launch(headless=True, args=[*CHROMIUM_ARGS, *CHROMIUM_EXTRA_ARGS])
    except Exception:
        await pw.stop()
        raise
    return browser, pw.stop


_pool: BrowserPool | None = None


def get_browser_pool() -> BrowserPool:
    """The service-wide pool, configured from Settings on first use."""
    global _pool
    if _pool is None:
        from app.config import get_settings

        s = get_settings()
        _pool = BrowserPool(
            max_tasks=s.MAX_CONCURRENT_BROWSER_TASKS,
            task_memory_mb=s.BROWSER_TASK_MEMORY_MB,
            recycle_after_tasks=s.BROWSER_RECYCLE_AFTER_TASKS,
            recycle_above_fraction=s.BROWSER_RECYCLE_ABOVE_FRACTION,
        )
    return _pool
