"""Standard-library checks. Pass a JSON path to print development diagnostics too."""
import json
import operator
from pathlib import Path
import sys
import unittest

from transfer.rules import explain, predict

# Independent specification of the public calendars: (start, exclusive end).
CASES = (None, (4, 6), (5, 7), (4, 7), (4, 8), (5, 8), (6, 8), (4, 9))


def select(predicate, optional=False):
    return ([0] if optional else []) + [i for i, (a, b) in enumerate(CASES[1:], 1) if predicate(a, b)]


class TestGrammar(unittest.TestCase):
    def check(self, text, expected):
        with self.subTest(text=text):
            self.assertEqual(predict(text), expected, explain(text))

    def test_bounds(self):
        for axis, expr, field in (("开始", "begins", lambda a, b: a),
                                  ("复机", "ends", lambda a, b: b),
                                  ("时长", "lasts", lambda a, b: b - a)):
            dur = axis == "时长"
            comparisons = (
                ("为", "exactly" if dur else "at", operator.eq),
                ("不等于", "different from", operator.ne),
                ("不超过" if dur else "不晚于", "at most" if dur else "by", operator.le),
                ("不少于" if dur else "不早于", "at least" if dur else "no earlier than", operator.ge),
                ("短于" if dur else "早于", "less than" if dur else "before", operator.lt),
                ("超过" if dur else "晚于", "more than" if dur else "after", operator.gt),
            )
            for cn, en, op in comparisons:
                for n in range(1, 11):
                    expected = select(lambda a, b: op(field(a, b), n))
                    self.check(f"M1 的{axis}{cn}{n}" + ("格" if dur else ""), expected)
                    self.check(f"An M1 outage {expr} {en} {n}" + (" slots" if dur else ""), expected)

    def test_occupancy(self):
        for t in range(3, 11):
            up = select(lambda a, b: t not in range(a, b), optional=True)
            down = select(lambda a, b: t in range(a, b))
            self.check(f"M1 在时刻{t}可以正常工作。", up)
            self.check(f"M1 在时刻{t}停机状态持续中。", down)
            self.check(f"M1 is down at time {t}.", down)
            self.check(f"M1 might stay online. If not, it is down at time {t}.", [0] + down)
            self.check(f"M1 从时刻{t}起可用。", select(lambda a, b: b <= t, optional=True))

    def test_intervals(self):
        for start in range(3, 8):
            for end in range(5, 11):
                expected = select(lambda a, b: (a, b) == (start, end))
                self.check(f"M1 从时刻{start}停机到时刻{end}复机。", expected)
                self.check(f"M1 检修窗口[{start}, {end})。", expected)
                self.check(f"M1 outage starts at {start} and ends at {end}.", expected)

    def test_relative(self):
        for delta in range(-3, 4):
            self.check(f"M1 需要停机，时长变化为{delta:+}格。", select(lambda a, b: b-a == 3+delta))
            if delta:
                change = ("缩短" if delta < 0 else "延长") + str(abs(delta)) + "格"
                # Without an explicit positive outage, reducing all 3 slots cancels it.
                self.check(f"M1 检修时长{change}。", select(lambda a, b: b-a == 3+delta, optional=3+delta == 0))
                move = ("提前" if delta < 0 else "延后") + str(abs(delta)) + "格"
                self.check(f"M1 复机{move}。", select(lambda a, b: b == 7+delta))
                self.check(f"M1 整体{move}。", select(lambda a, b: (a, b) == (4+delta, 7+delta)))

    def test_composition(self):
        self.check("M1 已取消检修。", [0])
        self.check("M1 will not shut down.", [0])
        self.check("M1 时长为零格。", [0])
        self.check("M1 允许不停机。", list(range(8)))
        self.check("M1 可能停机。", list(range(8)))
        self.check("M1 will have an outage.", list(range(1, 8)))
        self.check("M1 停机窗口维持不变。", [3])
        self.check("M1 只改复机时间，最早时刻8复机。", [4, 7])
        self.check("M1 只调整复机时刻至8。", [4])
        self.check("M1 开始时间延后1格，其他不变。", [2])
        self.check("M1 will be down for two slots.", [1, 2, 6])
        self.check("M1 停机时长不变，时刻4可用。", [5])
        self.check("M1 时刻6停着，时刻7可用。", [2, 3])
        self.check("M1 will be down at time 4 and time 7.", [4, 7])
        self.check("M1 停机时长最多两格，复机不早于8。", [6])
        self.check("M1 复机时刻为6或9。", [1, 7])
        self.check("M1 停机，复机至少提前一格。", [1])
        self.check("M1 时长最多缩短一格。", list(range(1, 8)))
        self.check("M1 复机不早于7且不晚于8。", [2, 3, 4, 5, 6])
        self.check("M1 时长大于2格且小于4格。", [3, 5])
        self.check("M1 时刻7已恢复。", [1, 2, 3])
        self.check("M1 时刻7复机。", [2, 3])
        self.check("M1 will be down at 5 but available at 6.", [1])
        self.check("M1 复机时间从7改到8。", [4, 5, 6])

    def test_invalid(self):
        for text in ("", "M1", "可能天气转晴", "M1 设备负责人换班。", "M1 时长为-1格。",
                     "M1 停机已取消。M1 必须停机。", "M1 复机早于7，最早时刻8复机。",
                     "M1 时刻6停着，同时在时刻6可用。", "M1 开始时刻5，复机时刻5。"):
            self.check(text, [])


def diagnostic(path):
    for split, rows in json.loads(Path(path).read_text(encoding="utf-8")).items():
        exact = 0
        for row in rows:
            answer = predict(row["message"])
            if answer != row["worlds"]:
                print(row["id"], "expected", row["worlds"], "got", answer, explain(row["message"]))
            else:
                exact += 1
        print(f"{split} {exact}/{len(rows)} exact (seen in development)")


if __name__ == "__main__":
    if len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        diagnostic(sys.argv.pop())
    unittest.main()
