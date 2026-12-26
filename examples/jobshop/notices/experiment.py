"""From a dated notice to a set of calendars. This module does not invoke a model."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from string import ascii_uppercase

from engine import MODES, WINDOWS, decide, validate

HERE = Path(__file__).resolve().parent
VIEWS = ("intervals", "derived")
LETTERS = ascii_uppercase[:len(WINDOWS)]
ACTIONS = ("commit", "clarify", "escalate")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def fingerprint(data):
    return sha256(canonical(data).encode()).hexdigest()


def load_json(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, "Duplicate JSON key")
            result[k] = v
        return result

    def bad(number):
        raise ValueError("Not finite: " + number)

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=bad)


PLAN = load_json((HERE / "plan.json").read_bytes())

INSTRUCTION = """你负责筛选所有可能的设备维修日历。M1 原本只在 [4,7) 停机，时长 3 个整数时间单位。
新通知陈述真实，A 到 H 中恰有一项会实际发生。只根据明确陈述与时间关系，保留所有没有被排除的选项。
左闭右开 [a,b) 表示从 a 开始检修，b 时刻已复机。起点或终点越大越晚。无停机时没有起止时刻。
只有明确说未改、保持、只调整另一端等，才能断定某个端点不变。不可默认未提及的端点不变。
提及确定的停机开始、复机、仍需检修或正时长即确认有停机。若只是某时刻不停机，无停机也可能成立。
通知可能是中文或英文。输出所有符合条件的大写字母，按菜单顺序相连，每个一次。不要解释、空格、标点或换行。"""


def permutation(pair, order):
    """Stable across Python hash seeds. No class, world or message content used."""
    require(type(order) is int and order in (0, 1), "Invalid reversal")
    base = sorted(range(len(WINDOWS)), key=lambda i: fingerprint(["notice-menu-v1", pair, i]))
    return base[::-1] if order else base


def option(index, view):
    require(type(index) is int and 0 <= index < len(WINDOWS) and view in VIEWS, "Unknown calendar")
    window = WINDOWS[index]
    text = "无停机" if window is None else "[%d,%d)" % window
    if view == "intervals":
        return text
    if window is None:
        return text + "，时长0，时长变化-3，起止变化不适用，停机时刻无"
    a, b = window
    ticks = "、".join(str(x) for x in range(a, b))
    return (f"{text}，时长{b-a}，时长变化{b-a-3:+d}，起点变化{a-4:+d}，"
            f"终点变化{b-7:+d}，停机时刻{ticks}")


def make_input(message, menu, view):
    """Notice labels and trial outcomes are deliberately absent from the call signature."""
    require(isinstance(message, str) and message.strip(), "Empty notice")
    require(all(type(i) is int for i in menu) and sorted(menu) == list(range(8)), "Not a permutation")
    options = "\n".join(f"{letter}  {option(i, view)}" for letter, i in zip(LETTERS, menu, strict=True))
    return {"messages": [{"role": "system", "content": INSTRUCTION},
                         {"role": "user", "content": f"候选日历\n{options}\n\n本次通知\n{message}"}],
            "generation": dict(PLAN["generation"]), "tools": []}


def parse(raw, finish, menu):
    """Decode a set. Do not extract a plausible substring from an explanation."""
    if type(raw) is not str or finish != "stop":
        return []
    text = raw.strip()
    if not re.fullmatch("[A-H]{1,8}", text) or len(set(text)) != len(text):
        return []
    return sorted(menu[LETTERS.index(ch)] for ch in text)


def validate_set(data):
    require(isinstance(data, dict) and set(data) == {"test", "dev"}, "Expected two splits")
    by_id, messages = set(), set()
    for split, count in (("dev", 4), ("test", 48)):
        rows = data[split]
        require(len(rows) == count, f"Wrong length {split}")
        meanings = {}
        for row in rows:
            require(set(row) == {"id", "pair", "message", "worlds"}, "Notice schema changed")
            require(all(isinstance(row[k], str) and row[k].strip() for k in ("id", "pair", "message")),
                    "Empty text or identifier")
            require(row["id"] not in by_id and row["message"] not in messages, "Duplicate notice")
            worlds = row["worlds"]
            require(isinstance(worlds, list) and worlds and all(type(i) is int and 0 <= i < 8 for i in worlds)
                    and sorted(set(worlds)) == worlds, "Missing or invalid reference")
            key = row["pair"]
            require(meanings.setdefault(key, worlds) == worlds, "Mismatched paraphrases")
            by_id.add(row["id"])
            messages.add(row["message"])
        if split == "test":
            require(len(meanings) == 24 and len(set(map(tuple, meanings.values()))) == 24
                    and set(Counter(r["pair"] for r in rows).values()) == {2}, "Expected 24 distinct paired sets")
            require(sum(len(w) == 1 for w in meanings.values()) == 8, "Expected eight singleton meanings")


def schedule(dataset):
    validate_set(dataset)
    trials = [(order, view) for order in (0, 1) for view in VIEWS]
    for split in ("dev", "test"):
        for index, notice in enumerate(dataset[split]):
            offset = index % 4
            for order, view in trials[offset:] + trials[:offset]:
                menu = permutation(notice["pair"], order)
                inputs = make_input(notice["message"], menu, view)
                yield {"id": notice["id"], "split": split, "view": view, "order": order,
                       "menu": menu, "inputSha256": fingerprint(inputs)}, inputs


def check_call(record, identity):
    required = {"raw", "finish", "promptSha256", "inputTokens", "outputTokens", "inferenceMs"}
    require(set(record) == required | set(identity)
            and all(canonical(record[k]) == canonical(v) for k, v in identity.items()), "Unexpected trial")
    require(all(type(record[k]) is int and record[k] > 0 for k in ("inputTokens", "outputTokens", "inferenceMs"))
            and record["outputTokens"] <= PLAN["generation"]["max_tokens"], "Invalid usage")
    require(record["finish"] in ("stop", "length") and type(record["raw"]) is str
            and re.fullmatch("[a-f0-9]{64}", record["promptSha256"]), "Missing model output identity")


def policy(pred, mode, name, menu):
    if not pred:
        return {"action": "invalid", "plan": None}
    if name == "first":
        return decide([next(i for i in menu if i in pred)], mode)
    if name == "ask_multi" and len(pred) > 1:
        return {"action": "clarify", "plan": None}
    require(name in ("ask_multi", "common"), "Unknown policy")
    return decide(pred, mode)


def outcome(worlds, mode, decision):
    goal = decide(worlds, mode)
    require(validate(worlds, mode, goal), "Solver and independent validator disagree")
    return {"target": goal["action"], "action": decision["action"],
            "valid": validate(worlds, mode, decision)}


def score(dataset, records):
    by_id = {row["id"]: row for split in ("dev", "test") for row in dataset[split]}
    result = []
    for (ident, _), record in zip(schedule(dataset), records, strict=True):
        check_call(record, ident)
        actual = by_id[ident["id"]]
        worlds = actual["worlds"]
        menu = ident["menu"]
        pred = parse(record["raw"], record["finish"], menu)
        outcomes = {strategy: {m: outcome(worlds, m, policy(pred, m, strategy, menu))
                               for m in MODES} for strategy in ("common", "ask_multi", "first")}
        result.append({**record, "pair": actual["pair"], "pred": pred, "exact": pred == worlds,
                       "missingWorlds": sorted(set(worlds)-set(pred)),
                       "addedWorlds": sorted(set(pred)-set(worlds)), "results": outcomes})
    return result
