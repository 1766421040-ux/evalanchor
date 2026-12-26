"""Translate literal time conditions to a candidate set without executing arbitrary code."""
from __future__ import annotations

import operator
import re

from engine import WINDOWS
from experiment import PLAN, make_input, parse, require

ARMS = ("A", "B", "B_prime", "C")
CMP = {"=": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt,
       "<=": operator.le, ">=": operator.ge}
ATOM = re.compile(r"(S|E|D|K|UP|DOWN)(=|!=|<=|>=|<|>)(0|[1-9][0-9]?)")

SYSTEM = """把设备维修通知翻译成一行约束。原计划 M1 在 [4,7) 停机，起点4，复机7，时长3。
时间为整数，左闭右开。故原停机的第一、二、三格分别是时刻4、5、6，时刻7已可用。通知可能是中英文。
只记录确定条件。未说的端点不默认不变。“从某时刻开始停机”和“某时刻处于停机状态”不同。
第一词三选一：
CANCEL 确认全程不停机。只输出这个词。
MUST 确认有停机。如明确了停机、开始、复机、正时长，或某时刻确实在检修。
MAYBE 无停机也允许。其余条件仅约束发生检修的情况。只知道某时刻可用，不能推断一定会检修。
其后写出必须同时成立的条件，以空格分隔，不加标点。条件内不用空格。
S 是开始时刻，E 是复机时刻，D 是时长，K 是与原计划保持原样的端点个数（0、1或2）。
比较符为 = != < > <= >=，右边只写计算好的非负整数，不要写公式。
DOWN=时刻 表示该时刻正在检修，UP=时刻 表示该时刻机器可以使用。这两个字段只能用等号。
示例：可能取消，若要停最早时刻12开始 → MAYBE S>=12
示例：检修从11点开始，13点恢复 → MUST S=11 E=13
示例：10点正在检修，14点已经可用 → MUST DOWN=10 UP=14
示例：必须停机，不超过6格，终点照旧 → MUST D<=6 E=7
不要补充理由、代码块、标题或额外条件。"""

LINK = """
另有一个八项菜单。第二行写 KEEP 和一个空格，接上同时满足第一行约束的所有字母，按菜单顺序相连。
请逐项检查八项，不能遗漏。只有无停机没有起止时刻。只有 MAYBE 和 CANCEL 允许无停机。
例如，若仅有 B、D、H 符合，第二行写 KEEP BDH。总共只输出两行。"""


def ask(arm, text, menu):
    if arm == "A":
        return make_input(text, menu, "intervals")
    require(arm in ("B", "C"), "Replay must not issue a model call")
    require(type(text) is str and text.strip(), "Empty ticket")
    if arm == "B":
        user = make_input(text, menu, "intervals")["messages"][1]["content"]
    else:
        require(menu == [], "The independent translator sees no options")
        user = "本次通知\n" + text
    return {"messages": [{"role": "system", "content": SYSTEM + (LINK if arm == "B" else "")},
                         {"role": "user", "content": user}],
            "generation": {**PLAN["generation"], "max_tokens": 96}, "tools": []}


def matches(window, conditions):
    start, end = window
    values = {"S": start, "E": end, "D": end-start, "K": int(start == 4)+int(end == 7)}
    for key, sign, number in conditions:
        if key in ("UP", "DOWN"):
            if (start <= number < end) != (key == "DOWN"):
                return False
        elif not CMP[sign](values[key], number):
            return False
    return True


def interpret(program):
    """All real candidates matching a short conjunction. Empty always fails."""
    if type(program) is not str or not program.isascii() or len(program) > 160:
        return []
    if not re.fullmatch(r"[ -~\t]+", program) or not program.strip():
        return []
    parts = program.split()
    if parts == ["CANCEL"]:
        return [0]
    if parts[0] not in ("MUST", "MAYBE") or len(parts) > 9:
        return []
    clauses = []
    for token in parts[1:]:
        match = ATOM.fullmatch(token)
        if not match:
            return []
        key, sign, value = match.groups()
        if (key in ("UP", "DOWN") and sign != "=") or (key == "K" and int(value) > 2):
            return []
        clauses.append((key, sign, int(value)))
    return [i for i, window in enumerate(WINDOWS)
            if (parts[0] == "MAYBE" if window is None else matches(window, clauses))]


def decode(row, arm):
    """Compare B's two output fields independently, requiring the same two-line envelope."""
    require(arm in ARMS and row["arm"] == ("B" if arm == "B_prime" else arm), "Wrong source")
    if row["finish"] != "stop":
        return [], ""
    raw = row["raw"].strip()
    if arm == "A":
        return parse(raw, row["finish"], row["menu"]), ""
    if arm == "C":
        return interpret(raw), raw
    lines = raw.splitlines()
    if len(lines) != 2:
        return [], ""
    program = lines[0].strip()
    if arm == "B_prime":
        return interpret(program), program
    pick = re.fullmatch(r"KEEP[ \t]+([A-H]{1,8})", lines[1].strip())
    return (parse(pick[1], row["finish"], row["menu"]) if pick else []), program
