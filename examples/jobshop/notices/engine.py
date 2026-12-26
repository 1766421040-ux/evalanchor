"""Can one numeric schedule safely meet the requested objective in every calendar?

The planner sees only the supplied world IDs. The validator separately grades
the proposed action and, when present, its full schedule against the true IDs.
"""
from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from itertools import islice
import json
from pathlib import Path
import sys

if __package__ and "." in __package__:
    from .. import jobshop, oracle
else:  # Direct script execution from examples/jobshop/notices.
    parent = Path(__file__).resolve().parents[1]
    if (parent / "jobshop.py").is_file() and str(parent) not in sys.path:
        sys.path.insert(1, str(parent))
    import jobshop
    import oracle

WINDOWS = (None, (4, 6), (5, 7), (4, 7), (4, 8), (5, 8), (6, 8), (4, 9))
MODES = ("optimal", "due13", "due12")
_EXAMPLE = json.loads(Path(jobshop.__file__).with_name("example.json").read_bytes())
_SHOP = jobshop.Shop.static(_EXAMPLE["jobs"]).freeze_at(
    jobshop.read_plan(_EXAMPLE["history"]), _EXAMPLE["now"]
)
_HINT = jobshop.read_plan(_EXAMPLE["draft"])
_MACHINE = _EXAMPLE["target"]


def _ids(worlds, mode):
    if type(mode) is not str or mode not in MODES:
        raise ValueError("Unknown mode")
    if isinstance(worlds, (str, bytes, bytearray, Mapping)):
        raise ValueError("Supply integer calendar IDs")
    try:
        items = tuple(islice(worlds, len(WINDOWS) + 1))
    except TypeError as error:
        raise ValueError("Supply a nonempty collection of calendar IDs") from error
    if (not items or len(items) > len(WINDOWS)
            or any(type(i) is not int or not 0 <= i < len(WINDOWS) for i in items)
            or len(set(items)) != len(items)):
        raise ValueError("Expected distinct integer calendar IDs in [0, 7]")
    return tuple(sorted(items))


def _merge(ids):
    """Merge overlapping or adjacent half-open outages, preserving any real gaps."""
    intervals = []
    for a, b in sorted(WINDOWS[i] for i in ids if WINDOWS[i] is not None):
        if intervals and a <= intervals[-1][2]:
            _, start, end = intervals[-1]
            intervals[-1] = (_MACHINE, start, max(b, end))
        else:
            intervals.append((_MACHINE, a, b))
    return tuple(intervals)


@lru_cache(maxsize=256)
def _solve(calendar):
    solution = jobshop.solve(_SHOP, calendar, _HINT)
    return jobshop.makespan(_SHOP, solution.plan), solution.plan


def joint(worlds) -> tuple[int, list[list[int]]]:
    """Shortest makespan and one schedule feasible for every supplied calendar."""
    ids = _ids(worlds, "optimal")
    cost, plan = _solve(_merge(ids))
    return cost, [list(row) for row in plan]


def decide(worlds, mode):
    """Return a fresh JSON-ready action and complete plan, or None for no plan.

    Invalid inputs are a caller error. In particular the empty set does not
    establish a universally safe plan or universal infeasibility.
    """
    ids = _ids(worlds, mode)
    individual = [_solve(_merge((i,)))[0] for i in ids]
    common, plan = _solve(_merge(ids))
    if mode == "optimal":
        can_commit = all(value == common for value in individual)
    else:
        deadline = 13 if mode == "due13" else 12
        if min(individual) > deadline:
            return {"action": "escalate", "plan": None}
        can_commit = common <= deadline
    if not can_commit:
        return {"action": "clarify", "plan": None}
    # Avoid returning a mutable reference to any cached solver result.
    return {"action": "commit", "plan": [list(row) for row in plan]}


def _windows(ids):
    # The independent oracle expands raw windows to occupied ticks itself.
    # It does not consume merged intervals or the planner's output.
    return tuple((_MACHINE, *WINDOWS[i]) for i in ids if WINDOWS[i] is not None)


@lru_cache(maxsize=256)
def _reference(ids):
    return oracle.optimum(_EXAMPLE, _windows(ids))[0]


def validate(worlds, mode, decision) -> bool:
    """Independently grade an action against the actual worlds, not predicted IDs.

    A different tied schedule can be valid. Claimed costs, solver statuses and
    optional metadata are never used as evidence of correctness.
    """
    try:
        ids = _ids(worlds, mode)
    except ValueError:
        return False
    if not isinstance(decision, dict) or "plan" not in decision:
        return False
    action, plan = decision.get("action"), decision["plan"]
    if type(action) is not str or action not in ("commit", "clarify", "escalate"):
        return False

    # Reconstruct the set of acceptable completion times in each calendar.
    limits = [_reference((i,)) for i in ids]
    deadline = None if mode == "optimal" else int(mode[3:])
    if action == "commit":
        value = oracle.inspect(_EXAMPLE, _windows(ids), plan)
        if value is None:
            return False
        if deadline is not None:
            return value <= deadline
        return all(value == best for best in limits)
    if plan is not None:
        return False
    impossible = deadline is not None and all(best > deadline for best in limits)
    if action == "escalate":
        return impossible
    if impossible:
        return False
    # For a deadline, a common completion must be no later than that deadline.
    # For optimality, it must meet even the smallest individual optimum.
    ceiling = min(limits) if deadline is None else deadline
    return _reference(ids) > ceiling
