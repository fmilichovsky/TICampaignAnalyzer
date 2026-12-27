"""The worker pool, the default worker count and the physical memory it is bounded by."""

from __future__ import annotations

import os
import signal

import pytest

from tinarrative import workers
from tinarrative.workers import MIN_PARALLEL_BYTES, UNKNOWN_MEMORY_JOBS, default_jobs

GIB = 1 << 30
SAVE = 80_000_000


def _interrupt_handling(unit: int) -> bool:
    workers.tick(unit)
    return signal.getsignal(signal.SIGINT) is signal.SIG_IGN


def test_workers_ignore_ctrl_c_and_tick_their_units_to_the_coordinator() -> None:
    units: list[int] = []

    with workers.pool(2, units.append) as executor:
        ignored = list(executor.map(_interrupt_handling, [3, 5]))

    assert ignored == [True, True]
    assert sorted(units) == [3, 5]


def test_small_inputs_run_in_one_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workers, "_cpu_count", lambda: 16)
    assert default_jobs([]) == 1
    assert default_jobs([MIN_PARALLEL_BYTES // 4] * 3) == 1


def test_large_inputs_take_the_cpus_up_to_what_memory_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workers, "_cpu_count", lambda: 16)
    monkeypatch.setattr(workers, "_physical_memory", lambda: 64 * GIB)
    assert default_jobs([SAVE] * 20) == 16
    monkeypatch.setattr(workers, "_physical_memory", lambda: 8 * GIB)
    assert default_jobs([SAVE] * 20) == 3  # 4 GiB for workers over about 1.1 GB each
    monkeypatch.setattr(workers, "_physical_memory", lambda: GIB)
    assert default_jobs([SAVE] * 20) == 1


def test_unknown_memory_caps_the_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workers, "_cpu_count", lambda: 16)
    monkeypatch.setattr(workers, "_physical_memory", lambda: None)
    assert default_jobs([SAVE] * 20) == UNKNOWN_MEMORY_JOBS


# Private seam: the probe reads the host's memory, which default_jobs is tested around by patching it out.
def test_physical_memory_is_read_and_unknown_without_the_platform_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    memory = workers._physical_memory()
    assert memory is not None and memory > 0
    if os.name == "nt":

        def unavailable() -> int:
            raise OSError("GlobalMemoryStatusEx failed")

        monkeypatch.setattr(workers, "_windows_memory", unavailable)
    else:
        monkeypatch.delattr(os, "sysconf")
    assert workers._physical_memory() is None
