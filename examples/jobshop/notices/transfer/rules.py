"""Small, deterministic M1 notice grammar. No model, file access or example lookup."""
import operator
import re
import unicodedata

WINDOWS = (None, (4, 6), (5, 7), (4, 7), (4, 8), (5, 8), (6, 8), (4, 9))
BASE = {"start": 4, "end": 7, "length": 3}
OPS = {"=": operator.eq, "!=": operator.ne, "<": operator.lt, ">": operator.gt,
       "<=": operator.le, ">=": operator.ge}

# Translate cues, not sentences. Longer multiword cues have priority.
LEXICON = (
    (r"but|and(?=\s+(?:it\s+)?(?:will\s+)?(?:return|restart|resume|end|begin|start|last|be\b|remain|available|down|offline|no\b))", ","),
    (r"have an?|there is an?", "有"),
    (r"may not|might not|possibly|possible|might|may|could|if|whether|not confirmed", "若"),
    (r"cancel(?:l?ed)?|called off|no outage|no downtime|without (?:an? )?outage|not shut down", "取消"),
    (r"confirmed|definitely|must|will", "要"),
    (r"no (?:more|longer) than|at most|up to", "至多"),
    (r"no later than|not later than|by", "最迟"),
    (r"no earlier than|not earlier than|at least", "至少"),
    (r"(?:earlier|before) or (?:later|after)|different from|except|other than|not equal to", "不同"),
    (r"or", "或"),
    (r"as long as|same (?:length|duration)", "时长不变"),
    (r"on time|as (?:originally )?planned|on schedule|unchanged|no change|stays? the same", "照旧"),
    (r"original(?:ly)?|initial(?:ly)?|previous(?:ly)?", "原定"),
    (r"return(?:s)? to service|back online|resume(?:s)?|restart(?:s)?|end(?:s)?|finish(?:es)?", "复机"),
    (r"shut(?:s)? down", "停机"), (r"begin(?:s)?|start(?:s)?", "开始"),
    (r"duration|last(?:s|ing)?|length|for", "时长"),
    (r"outage|maintenance|downtime|shutdown", "停机"),
    (r"not down|not offline", "可用"),
    (r"down|unavailable|offline|out of service|not available|not online", "停着"),
    (r"available|on ?line|operational|running|up", "可用"),
    (r"throughout|all the time", "全程"),
    (r"entire|whole|both endpoints", "整体"),
    (r"longer|more than|greater than", "长于"),
    (r"shorter|less than|fewer than", "短于"),
    (r"later|after|delayed|postponed", "晚"),
    (r"earlier|before|advanced", "早"),
    (r"from", "从"), (r"to|until", "到"), (r"onwards?", "起"), (r"time|tick", "时刻"),
    (r"slots?|units?", "格"),
)
NUMS = "zero one two three four five six seven eight nine ten".split()
CN = "零一二三四五六七八九十"


def normalize(message):
    text = unicodedata.normalize("NFKC", message).casefold().replace("m1", "")
    for pattern, replacement in LEXICON:
        text = re.sub(r"\b(?:" + pattern + r")\b", replacement, text)
    text = re.sub(r"\b(" + "|".join(NUMS) + r")\b", lambda m: str(NUMS.index(m[0])), text)
    text = re.sub(r"\s+|(?<=\d)个", "", text)
    text = re.sub(r"两(?=个?格)", "二", text)
    text = re.sub(r"[" + CN + r"](?=个?格)|(?<=时刻)[" + CN + "]", lambda m: str(CN.index(m[0])), text)
    text = text.replace("个格", "格")
    text = re.sub(r"恢复原(?:计划|安排|方案)", "按原", text)
    text = re.sub(r"(?:未|没有|并未|不会)取消", "确认", text)
    text = re.sub(r"(?:从|由)(?:时刻)?\d+(?:改|调|移)(?:到|至|为)", "改为", text)
    text = re.sub(r"原(?:来|先|计划|本|定)?(?:的)?", "原", text)
    text = re.sub(r"恢复(?:运行|生产|服务|工作)?|重启|结束|终点|截止时间|重新开机", "复机", text)
    text = re.sub(r"起点|开工|起始", "开始", text)
    text = re.sub(r"不(?:可用|能加工)|无法(?:加工|使用|工作)|停机状态|停运中|(?:依然|仍|还)(?:在|然|是|会)?停机|仍未复机", "停着", text)
    text = re.sub(r"正常(?:加工|工作|运行|生产)|可以使用|能加工|在线|开着", "可用", text)
    text = re.sub(r"停的时间|总长|持续(?!中)(?:时间)?|历时|长度", "时长", text)
    text = re.sub(r"往后(?:挪|推|移)|后移|延后|推迟|延迟", "晚", text)
    text = re.sub(r"往前(?:挪|推|移)|前移|提前", "早", text)
    text = re.sub(r"([早晚]|缩短|延长)(不超过|最多|不少于|至少)(?=\d+格)", r"\2\1", text)
    text = re.sub(r"(时刻\d+)已(?:经)?复机", r"最迟\1复机", text)
    def original_tick(m):
        if m[1]:
            return "时刻" + str(BASE["start"] + int(m[1]) - 1)
        return "时刻" + str(BASE["start"] if m[2] == "首" else BASE["end"] - 1)

    text = re.sub(r"原(?:停机|检修)?(?:窗口)?的?(?:第(\d+)|([首末尾]))格", original_tick, text)
    text = re.sub(r"原复机前(?:的?最后)?(\d+)格", lambda m: "时刻" + str(BASE["end"] - int(m[1])), text)
    text = re.sub(r"原复机(?:的?那一刻|时刻|时间)", "时刻7", text)
    text = re.sub(r"(^|[,。.!?;])((?:到|到了|在|当|至)?时刻\d+),(?=[^,。.!?;\d]{0,8}(?:可用|停着|复机|开始))", r"\1\2", text)
    text = re.sub(r"\[(\d+),(\d+)\)", r"从时刻\1到时刻\2", text)
    text = re.sub(r"(\d+)(开始|停机|检修)?(?=时长\d+格)", r"\1\2,", text)
    text = re.sub(r"(?<=\d)(?=时刻\d+复机)", ",", text)
    text = re.sub(r"(?:变化|改变量|变动)(?:为)?([+-])(\d+)格?", r"变化\1\2格", text)
    return text


BOUNDS = (
    ("!=", r"不同|不等于|并?非|不是|不在|早或晚|晚或早"),
    ("<=", r"最晚|最迟|至多|最多|最长|上限|不(?:会|能|得|可|应)?(?:晚|超过|多于|长于|大于)|以内|<="),
    (">=", r"最早|至少|最少|最短|下限|不(?:会|能|得|可|应)?(?:早|少于|短于|低于|小于)|以上|>="),
    ("<", r"早|短于|少于|不到|小于|之前|<"),
    (">", r"晚|长于|多于|超过|大于|之后|>"),
)
SHIFT = r"(?<![最至时])([早晚少多长短]|缩短|延长|增加|减少|变化[+-])(?:了|出|去)?(\d+)格"
UNCHANGED = r"照旧|准点|原样|不变|没(?:有)?变|不动|未改|同原|按原|依原|沿用|仍是原|原(?:相同|一致|一样)"


def numeric(clause, field):
    """A comparison against an absolute value, an offset or the original value."""
    base = BASE[field]
    delta = re.search(SHIFT, clause)
    reversed_delta = re.search(r"(\d+)格(早|晚|长于|短于)", clause)
    n = re.search(r"-?\d+", clause)
    op = next((op for op, pattern in BOUNDS if re.search(pattern, clause)), "=")
    if delta or reversed_delta:
        sign, size = delta.groups() if delta else reversed_delta.groups()[::-1]
        offset = -1 if sign in ("早", "少", "短", "缩短", "减少", "变化-", "短于") else 1
        if offset < 0 and re.search("至多|最多|至少|最少|不超过|不少于", clause):
            op = {"<=": ">=", ">=": "<="}.get(op, op)
        return (op if op in ("<=", ">=", "!=") else "="), base + offset * int(size)
    if n:
        return op, int(n[0])
    if re.search(UNCHANGED, clause) and not re.search("可以|允许", clause):
        return "=", base
    if "原" in clause:
        if field == "length" and op == "=":
            op = ">" if re.search(r"长$|更长|更久", clause) else "<" if re.search("短$|更短", clause) else "="
        if op != "=":
            return op, base
    return None


OPTIONAL = r"若|如果|要是|一旦|是否|不一定|未必|可能(?!改|变|早|晚)|未确定会|不确定会|说不准|如停机|(?:可以|允许)不停|不停机也可"
CANCEL = r"取消|(?:全程|整轮|全时段|一直)(?:可用|运行)|可用全程|(?:不再(?:需要?)?|不会|不需要?|无需|不|没有)(?:停机|检修)"
REQUIRED = r"(?:要|须|需|确定|确认|安排了|会|有|将)(?:进行|有)?(?:停机|检修)|(?:停机|检修)(?:已经|已)?确认"
AXES = {"start": r"开始|何时停|从.+停机", "end": r"复机", "length": r"时长|缩短|延长"}
UNKNOWN = r"不清楚|未知|待报|没报|没定|未定|未确定|等通知|没有消息|待定|不详|无限定|没[有]?说"
BREAK = r"[,。.!?;]|但(?:是)?|并且|且|(?:同时|以及)(?=复机|开始|时长|时刻)"


def explain(message: str) -> dict:
    """Show normalized cues and the conjunction used to enumerate calendars."""
    text = normalize(message)
    optional = bool(re.search(OPTIONAL, text))
    cancel = required = False
    rules = []
    last = None
    for c in re.split(BREAK, text):
        if not c:
            continue
        ticks = [int(n) for n in re.findall(r"\d+", c)]
        if not re.search(OPTIONAL, c):
            canceled = bool(re.search(CANCEL, c))
            cancel |= canceled and not ticks
            required |= bool(re.search(REQUIRED, c)) and not canceled and not re.search("未确认|未确定|不要", c)
        if re.search(UNKNOWN, c) and not re.search(r"\d", c):
            continue
        if len(ticks) == 2 and re.search(r"\d.*(?:至|到)\D*\d", c) and re.search("停机|检修|停着|开始|复机", c):
            rules.extend([("start", "=", ticks[0]), ("end", "=", ticks[1])])
            continue
        if ticks and "时长" not in c and re.search("可用|停着|不停机|(?:和|与|、).+停机", c):
            up = "可用" in c or "不停机" in c
            if (up and "停着" in c) or ("或" in c and len(ticks) > 1):
                rules.append(("unsupported", "=", 0))
                continue
            if up and re.search(r"从.+|每1格|以后|之后|往后", c):
                rules.append(("available_from", "<=", ticks[0]))
            else:
                rules.extend(("up" if up else "down", "=", t) for t in ticks)
            continue
        if re.search(r"(?:删|去掉|移除).*(?:首|第一)格.*(?:末|尾)格", c):
            rules.extend([("length", "=", BASE["length"] - 1), ("fixed", "=", 1)])
            continue
        fields = [k for k, regex in AXES.items() if re.search(regex, c)]
        if re.search(r"整体|整个窗口|起止|两端|两个端点", c) or (
                not fields and re.search(UNCHANGED, c) and re.search("原|窗口|停机|检修", c)):
            fields = ["start", "end"]
        if len(fields) == 2 and re.search(r"(?:恰好|只有|仅有|正好)(?:有)?[一1]个", c) and re.search(UNCHANGED, c):
            rules.append(("fixed", "=", 1))
            continue
        if not fields:
            if last in ("start", "end") and re.search("其他|其余|另一端", c) and re.search(UNCHANGED, c):
                fields = ["start" if last == "end" else "end"]
            elif "格" in c and not re.search(r"早|晚", c):
                fields = ["length"]
            elif re.search(r"停机|检修", c) and ticks:
                fields = ["start"]
            elif last and (re.search(r"准点|最迟", c) or any(re.search(p, c) for _, p in BOUNDS)):
                fields = [last]
        if len(fields) == 1:
            last = fields[0]
            if last != "length" and re.search("只把|只改|仅改|只调整|仅调整", c):
                other = "start" if last == "end" else "end"
                rules.append((other, "=", BASE[other]))
            if len(ticks) > 1 and "或" in c:
                rules.append((last, "in", ticks))
                continue
        for field in fields:
            value = numeric(c, field)
            if value:
                if field == "length" and value == ("=", 0):
                    cancel = True
                else:
                    rules.append((field, *value))

    known = (optional and re.search("停机|检修|可用|停着|运行|取消", text)) or required or cancel or bool(rules)
    must = required or (not optional and any(k not in ("up", "available_from") for k, _, _ in rules))

    def matches(window):
        if any(key == "unsupported" for key, _, _ in rules):
            return False
        if window is None:
            return not must
        if cancel:
            return False
        a, b = window
        values = {"start": a, "end": b, "length": b - a,
                  "fixed": (a == BASE["start"]) + (b == BASE["end"])}
        for key, op, n in rules:
            if key in ("up", "down"):
                if (a <= n < b) != (key == "down"):
                    return False
            elif key == "available_from":
                if b > n:
                    return False
            elif op == "in":
                if values[key] not in n:
                    return False
            elif not OPS[op](values[key], n):
                return False
        return True

    return {"text": text, "constraints": rules, "optional": optional, "required": must, "cancel": cancel,
            "worlds": [i for i, window in enumerate(WINDOWS) if known and matches(window)]}


def predict(message: str) -> list[int]:
    return explain(message)["worlds"]
