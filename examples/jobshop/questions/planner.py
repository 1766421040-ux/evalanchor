"""Decision trees for truthful binary maintenance questions.

A world mask contains the outage slots which would be occupied in that world.
The planner receives a *set* of such masks. It never receives the hidden one.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache, reduce
from operator import or_


@dataclass(frozen=True, slots=True)
class Node:
    action: str
    question: int | None = None
    yes: Node | None = None
    no: Node | None = None


@dataclass(frozen=True, slots=True)
class Tree:
    worlds: tuple[int, ...]
    root: Node


def plan(worlds, stop, *, policy="decision", weights=None, budget=None,
         questions=None, charge="call"):
    """Minimize unresolved mass and then total questions paid by all worlds.

    stop(candidates) must return an action common to all remaining worlds,
    or None if further evidence is needed. Singleton states must be decidable.
    Each query asks whether *any* of its selected slots is down. By default
    each call costs one unit. Set charge="slot" to pay for every slot read.
    Positive integer weights keep comparisons exact even under prior shifts.
    """
    worlds = tuple(worlds)
    if not worlds or any(type(w) is not int or not 0 <= w < 4096 for w in worlds):
        raise ValueError("expected nonempty worlds of at most twelve outage slots")
    if len(set(worlds)) != len(worlds):
        raise ValueError("world masks must be distinct")
    if policy not in ("identify", "balanced", "balanced_best", "decision"):
        raise ValueError("unknown question policy")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("question budget must be a nonnegative integer or None")
    if weights is None:
        weights = {w: 1 for w in worlds}
    if (set(weights) != set(worlds) or any(type(k) is not int for k in weights)
            or any(type(x) is not int or x <= 0 for x in weights.values())):
        raise ValueError("each world needs a positive integer weight")

    if charge not in ("call", "slot"):
        raise ValueError("unknown cost model")
    if questions is None:
        questions = tuple(1 << i for i in range(max(worlds).bit_length()))
    else:
        questions = tuple(questions)
        if any(type(q) is not int or not 0 < q < 4096 for q in questions):
            raise ValueError("invalid query mask")

    # A question and a calendar are bit masks of slots. A state is a bit
    # mask of *world indices*, so it can retain noncontiguous possibilities.
    worlds = tuple(sorted(worlds))
    bits = [(1 << i, w) for i, w in enumerate(worlds)]
    replies = {q: sum(bit for bit, w in bits if w & q) for q in questions}
    uniform = all(weight == 1 for weight in weights.values())

    @cache
    def weight(state):
        if uniform:
            return state.bit_count()
        return sum(weights[w] for bit, w in bits if bit & state)

    @cache
    def build(state, left):
        if policy != "identify" or state.bit_count() == 1:
            remaining = tuple(w for bit, w in bits if state & bit)
            action = stop(remaining)
            if action in ("commit", "escalate"):
                return 0, 0, Node(action)
            if action is not None or len(remaining) == 1:
                raise ValueError("invalid terminal decision")
        mass = weight(state)
        if left == 0:
            return mass, 0, Node("defer")

        splits = []
        for q, positive in replies.items():
            yes = state & positive
            if yes and yes != state:
                splits.append((abs(2*weight(yes)-mass), q.bit_count(), q, yes, state ^ yes))
        if not splits:
            raise ValueError("offered questions cannot separate the decision cases")
        if policy == "balanced":
            splits = [min(splits)]
        elif policy == "balanced_best":
            # Stronger than a fixed slot ordering. Among equally balanced
            # splits, choose the one with the best downstream decision cost.
            least = min(splits)[0]
            splits = [s for s in splits if s[0] == least]
        next_left = None if left is None else left-1
        best = None
        for imbalance, width, q, yes, no in splits:
            missing_y, cost_y, yes_node = build(yes, next_left)
            missing_n, cost_n, no_node = build(no, next_left)
            units = width if charge == "slot" else 1
            rank = (missing_y + missing_n, units*mass + cost_y + cost_n, imbalance, width, q)
            if best is None or rank < best:
                best = rank
                node = Node("ask", q, yes_node, no_node)
        return best[0], best[1], node

    root = build((1 << len(worlds))-1, budget)[2]
    build.cache_clear()
    weight.cache_clear()
    return Tree(worlds, root)


def walk(tree, answer):
    """Ask one question at a time. Charge even for an unanswered request."""
    remaining, node = tree.worlds, tree.root
    trace = []
    while node.action == "ask":
        reply = answer(node.question)
        trace.append((node.question, reply))
        if reply is None:
            return "defer", remaining, trace
        if type(reply) is not bool:
            raise ValueError("expected yes, no or no response")
        remaining = tuple(w for w in remaining if bool(w & node.question) == reply)
        if not remaining:
            raise ValueError("no calendar matches the replies")
        node = node.yes if reply else node.no
    return node.action, remaining, trace


class Frontier:
    """The deadline is achievable iff an accepted set covers every required slot."""

    def __init__(self, bits, evidence):
        if type(bits) is not int or not 1 <= bits <= 12:
            raise ValueError("expected one to twelve slots")
        self.limit = 1 << bits
        self.accepted = {int(m): witness for m, witness in evidence["accepted"].items()}
        self.rejected = tuple(evidence["rejected"])
        if {str(m) for m in self.accepted} != set(evidence["accepted"]):
            raise ValueError("noncanonical mask")
        for side in (list(self.accepted), self.rejected):
            if any(type(m) is not int or not 0 <= m < self.limit for m in side):
                raise ValueError("invalid mask")
            if len(set(side)) != len(side) or any(a != b and a & b == a for a in side for b in side):
                raise ValueError("redundant frontier")
        if any(not isinstance(rows, (tuple, list)) or not rows or any(
            not isinstance(row, (tuple, list)) or not row or
            any(type(t) is not int or t < 0 for t in row) for row in rows
        ) for rows in self.accepted.values()):
            raise ValueError("expected nonempty schedules of integer start times")
        # A caller editing a returned schedule must not corrupt every later branch.
        self.accepted = {m: tuple(map(tuple, rows)) for m, rows in self.accepted.items()}
        self._proofs = []
        for m in range(self.limit):
            found = next((k for k in self.accepted if m & k == m), None)
            impossible = any(m & k == k for k in self.rejected)
            if impossible == (found is not None):
                raise ValueError(f"contradictory or incomplete evidence at mask {m}")
            self._proofs.append(found)

    def witness(self, mask):
        if type(mask) is not int or not 0 <= mask < self.limit:
            raise ValueError("invalid slot mask")
        return self.accepted.get(self._proofs[mask])

    def stop(self, worlds):
        if not worlds:
            raise ValueError("empty candidate set")
        union = reduce(or_, worlds)
        if self.witness(union) is not None:
            return "commit"
        if all(self.witness(w) is None for w in worlds):
            return "escalate"
        return None
