"""A frozen shop, disjoint possible outage slots and integer start times."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path


@dataclass(frozen=True)
class Shop:
    jobs: tuple[tuple[tuple[int, int], ...], ...]   # machine and duration
    history: tuple[tuple[int, ...], ...]
    now: int
    slots: tuple[tuple[int, int, int], ...]        # machine and [start, end)

    @classmethod
    def read(cls, jobs, history, now, slots):
        """Check the history before using it to freeze the past."""
        if type(now) is not int or now < 0:
            raise ValueError("expected a nonnegative clock")
        jobs = tuple(tuple((m, d) for m, d in row) for row in jobs)
        if not jobs or not all(jobs) or any(
            type(m) is not int or type(d) is not int or m < 0 or d < 1
            for row in jobs for m, d in row
        ):
            raise ValueError("invalid machine or duration")
        history = tuple(tuple(row) for row in history)
        slots = tuple(tuple(slot) for slot in slots)
        shop = cls(jobs, history, now, slots)
        if not shop.valid(history, 0, None):
            raise ValueError("invalid history")
        machines = {m for row in jobs for m, _ in row}
        if not 1 <= len(slots) <= 12:
            raise ValueError("expected 1 to 12 outage slots")
        ends = {}
        for m, a, b in slots:
            if any(type(t) is not int for t in (m, a, b)) or m not in machines or not now <= a < b:
                raise ValueError("invalid slot")
        for m, a, b in sorted(slots):
            if ends.get(m, now) > a:
                raise ValueError("overlapping slots on one machine")
            ends[m] = b
        return shop

    def valid(self, starts, mask, due):
        """Check a supplied witness, independently of a solver's status."""
        if type(mask) is not int or not 0 <= mask < 1 << len(self.slots):
            return False
        if due is not None and type(due) is not int:
            return False
        if not isinstance(starts, (list, tuple)) or len(starts) != len(self.jobs):
            return False
        busy = defaultdict(list)
        for row, jobs, past in zip(starts, self.jobs, self.history, strict=True):
            if not isinstance(row, (list, tuple)) or len(row) != len(jobs):
                return False
            end = 0
            for t, (m, d), fixed in zip(row, jobs, past, strict=True):
                if type(t) is not int or t < end or (due is not None and t + d > due):
                    return False
                if (fixed < self.now and t != fixed) or (fixed >= self.now and t < self.now):
                    return False
                end = t + d
                busy[m].append((t, end))
        for j, (m, a, b) in enumerate(self.slots):
            if mask & (1 << j):
                busy[m].append((a, b))
        for queue in busy.values():
            queue.sort()
            if any(left[1] > right[0] for left, right in zip(queue, queue[1:])):
                return False
        return True


def read_jobs(root: Path, name: str, info: dict):
    """Read an unchanged local JSPLIB instance. No network access or imports."""
    raw = (root / "instances" / name).read_bytes()
    if sha256(raw).hexdigest() != info["sha256"]:
        raise ValueError(f"instance digest mismatch: {name}")
    rows = [list(map(int, line.split())) for line in raw.decode().splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    n, m = rows.pop(0)
    if ((n, m) != (info["jobs"], info["machines"]) or n != len(rows)
            or any(len(row) != 2*m or sorted(row[::2]) != list(range(m)) for row in rows)):
        raise ValueError(f"invalid instance: {name}")
    return tuple(tuple(zip(row[::2], row[1::2])) for row in rows)


def scenario(jobs, history, static):
    now = static // 3
    unit = (static - now + 9) // 10
    load = defaultdict(int)
    release = defaultdict(lambda: now)
    for row, times in zip(jobs, history, strict=True):
        for (m, d), start in zip(row, times, strict=True):
            load[m] += max(0, start + d - max(start, now))
            if start < now:
                release[m] = max(release[m], start + d)
    machines = sorted(load, key=lambda m: (-load[m], m))[:2]
    slots = [(m, release[m] + i*unit, release[m] + (i+1)*unit)
             for m in machines for i in range(5)]
    shop = Shop.read(jobs, history, now, slots)
    if not shop.valid(history, 0, static):
        raise ValueError("history exceeds static horizon")
    return shop


# No outage or a contiguous outage spanning one or two slots on one machine.
WORLDS = (0, *(1 << i for i in range(10)), *(3 << i for i in range(9) if i != 4))
# Contiguous ranges contained in one machine's five-slot menu.
RANGES = tuple(((1 << width) - 1) << (base + start)
               for base in (0, 5) for start in range(5) for width in range(1, 6-start))
