#!/usr/bin/env python3
"""Read-only verification. Uses only the Python 3.12 standard library."""
from collections import Counter, defaultdict
import hashlib
import json
import operator
from pathlib import Path
import re


BASE = Path(__file__).resolve().parent
# Byte-level seals. This script never updates them.
SHA256 = {
    "fresh.json": "23fb40304fbc6a4d03364be66a95097d88b9e7a1964c56f6950635d13006b39b",
    "check_blind.json": "216dd6cc5e50c919f3c9c7d6d2d3fb16a6b5ba5ba920b6703e986e671a776d02",
    "blind_map.json": "d15f8fbaa26af1c2f500864405acb863a67631c6e5cc1e03e98fb7726c3a08e0"
}
# Index 0 means no downtime, other indices identify half-open intervals [s, e).
CALENDAR = (None, (4, 6), (5, 7), (4, 7), (4, 8), (5, 8), (6, 8), (4, 9))
EARLIEST = (11, 12, 13, 13, 14, 14, 12, 15)
OPS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt,
       "<=": operator.le, ">": operator.gt, ">=": operator.ge}
FORBIDDEN = set(
    "06 23 0126 23457 1347 047 01 126 25 35 04567 0123 123 12345 12 "
    "12356 0256 4567 14567 456".split()
)
# Item-specific translations of the sealed notifications.
# Values are (pair, shutdown policy, *conjunctive clauses).
# Conditional s/e/d constraints apply only if an outage takes place.
RULES = {
    "t01": ("q10", "must", ("s", ">", 4), ("d", ">", 2)),
    "t02": ("q03", "must", ("d", "=", 3), ("up", 7)),
    "t03": ("q14", "must", ("d", "!=", 3)),
    "t04": ("q13", "must", ("d", ">", 3), ("e", "<=", 8)),
    "t05": ("q06", "must", ("up", 5), ("down", 6)),
    "t06": ("q04", "must", ("e", "=", 8), ("d", ">=", 3)),
    "t07": ("q06", "must", ("up", 5), ("down", 6)),
    "t08": ("q12", "must", ("down", 8)),
    "t09": ("q05", "must", ("d", ">", 3)),
    "t10": ("q15", "must", ("e", ">=", 8), ("d", ">=", 3), ("d", "!=", 4)),
    "t11": ("q08", "must", ("s", ">", 4), ("e", "<=", 7)),
    "t12": ("q11", "cancel"),
    "t13": ("q07", "must", ("down", 5), ("e", ">=", 7), ("e", "<=", 8)),
    "t14": ("q08", "must", ("up", 4), ("up", 7)),
    "t15": ("q09", "may", ("s", ">", 4), ("d", "=", 2)),
    "t16": ("q13", "must", ("d", ">", 3), ("up", 8)),
    "t17": ("q15", "must", ("down", 7), ("d", ">", 2), ("d", "!=", 4)),
    "t18": ("q09", "may", ("d", "=", 2), ("up", 4)),
    "t19": ("q16", "may", ("up", 8)),
    "t20": ("q10", "must", ("up", 4), ("d", ">=", 3)),
    "t21": ("q11", "cancel"),
    "t22": ("q16", "may", ("up", 8)),
    "t23": ("q02", "must", ("down", 5), ("up", 6)),
    "t24": ("q03", "must", ("d", "=", 3), ("e", "<=", 7)),
    "t25": ("q01", "must", ("d", ">=", 3), ("down", 7)),
    "t26": ("q14", "must", ("d", "!=", 3)),
    "t27": ("q07", "must", ("down", 5), ("e", ">", 6), ("e", "<", 9)),
    "t28": ("q05", "must", ("d", ">=", 4)),
    "t29": ("q12", "must", ("down", 8)),
    "t30": ("q04", "must", ("d", ">=", 3), ("e", "=", 8)),
    "t31": ("q02", "must", ("down", 5), ("up", 6)),
    "t32": ("q01", "must", ("d", ">", 2), ("e", ">=", 8)),
}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def unique_object(fields):
    obj = dict(fields)
    require(len(obj) == len(fields), "duplicate JSON key")
    return obj


def load_sealed(name):
    data = (BASE / name).read_bytes()
    require(hashlib.sha256(data).hexdigest() == SHA256[name], "SHA-256 mismatch: " + name)
    if name != "blind_map.json":
        require(len(data.splitlines()) == 32, "expected one item per line: " + name)
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)


def passes(interval, clause):
    if clause[0] in ("down", "up"):
        state, t = clause
        down = interval is not None and interval[0] <= t < interval[1]
        return down == (state == "down")
    field, op, value = clause
    if interval is None:
        return True
    start, end = interval
    return OPS[op]({"s": start, "e": end, "d": end - start}[field], value)


def solve(policy, *clauses):
    require(policy in {"must", "may", "cancel"}, "unknown shutdown policy")
    require((len(clauses) == 0 if policy == "cancel" else 1 <= len(clauses) <= 3),
            "wrong number of clauses")
    for c in clauses:
        require(type(c[-1]) is int, "expected an integer literal")
        if c[0] in {"up", "down"}:
            require(len(c) == 2, "invalid state predicate")
        else:
            require(len(c) == 3 and c[0] in {"s", "e", "d"} and c[1] in OPS,
                    "invalid numeric predicate")
    kept = []
    for world, interval in enumerate(CALENDAR):
        if interval is None and policy == "must":
            continue
        if interval is not None and policy == "cancel":
            continue
        if all(passes(interval, c) for c in clauses):
            kept.append(world)
    return kept


def check_order(groups):
    require(all(left != right for left, right in zip(groups, groups[1:])),
            "adjacent items from the same pair")


def main():
    rows = load_sealed("fresh.json")
    blind = load_sealed("check_blind.json")
    key = load_sealed("blind_map.json")
    ids = [f"t{i:02d}" for i in range(1, 33)]
    codes = [f"b{i:02d}" for i in range(1, 33)]
    require(type(rows) is list and [r["id"] for r in rows] == ids, "bad item IDs")
    require(set(RULES) == set(ids), "missing or extra rule")
    require(len({r["message"] for r in rows}) == 32, "duplicate notification")
    check_order([r["pair"] for r in rows])
    groups = defaultdict(list)
    for row in rows:
        item = row["id"]
        require(set(row) == {"id", "pair", "message", "worlds"}, "bad fields " + item)
        require(isinstance(row["message"], str) and row["message"].strip(), "empty " + item)
        pair, policy, *tests = RULES[item]
        require(row["pair"] == pair, "wrong pair " + item)
        worlds = row["worlds"]
        require(type(worlds) is list and worlds and all(type(w) is int for w in worlds),
                "invalid worlds " + item)
        require(worlds == solve(policy, *tests), "world set mismatch " + item)
        groups[pair].append(row)
    require(set(groups) == {f"q{i:02d}" for i in range(1, 17)}, "bad pair IDs")
    bilingual = 0
    results = set()
    for pair, versions in groups.items():
        require(len(versions) == 2, "wrong pair size " + pair)
        a, b = versions
        require(a["worlds"] == b["worlds"], "pair disagreement " + pair)
        zh = sum(bool(re.search(r"[\u4e00-\u9fff]", r["message"])) for r in versions)
        require(zh >= 1, "pair without Chinese variant " + pair)
        bilingual += (zh == 1)
        results.add(tuple(a["worlds"]))
    require(bilingual == 4 and len(results) == 16, "coverage or language count")
    require({x[0] for x in results if len(x) == 1} == set(range(8)), "singletons")
    multi = {x for x in results if len(x) > 1}
    require(len(multi) == 8, "multi-answer count")
    require(not ({"".join(map(str, x)) for x in multi} & FORBIDDEN), "previous answer set")
    missed = {x for x in multi if min(EARLIEST[w] for w in x) > 13}
    require(missed == {(4, 5, 7), (4, 7), (4, 5), (5, 7)}, "late-only coverage")
    require(any(max(EARLIEST[w] for w in x) <= 13 for x in multi), "all-on-time coverage")
    require(any(0 in x for x in multi), "optional shutdown coverage")
    require(type(blind) is list and [r["code"] for r in blind] == codes, "bad blind codes")
    require(type(key) is dict and set(key) == set(codes) and set(key.values()) == set(ids),
            "blind key is not a bijection")
    by_id = {r["id"]: r for r in rows}
    for i, b in enumerate(blind):
        require(set(b) == {"code", "message"}, "blind data contains extra fields")
        source = by_id[key[b["code"]]]
        require(source["id"] != ids[i], "fixed position in blind permutation")
        require(source["message"] == b["message"], "blind message mismatch")
    check_order([by_id[key[b["code"]]]["pair"] for b in blind])
    print("OK: 32 notices, 16 pairs, 4 bilingual, 8 singleton, 8 new multi-answer.")
    print("Multi-answer size counts:", dict(sorted(Counter(map(len, multi)).items())))
    print("32 blind copies checked. All three SHA-256 seals match.")
    for name, digest in SHA256.items():
        print(digest, name)


if __name__ == "__main__":
    main()
