# 离线核对自己的 τ² 航空日志

在仓库中 `audit.py` 所在目录运行。使用 macOS 或 Linux 和 Python 3.12 以上版本，保留仓库原有目录结构。只需 Python 标准库，无需联网、模型或公开样本。

```sh
python3.12 -B scan.py --input my-airline.json --output my-report.json
```

输入是一个 UTF-8 JSON 对象，含非空的 `simulations` 数组，每次运行须有非空的 `messages` 数组和带 `role` 的消息。若提供 `info.environment_info.domain_name`，其值须为 `airline`。程序一次读入一个文件。输入须为普通文件，输出须是现有目录下的新文件，两条路径及其上层目录都不能经过软链接。请使用实际路径。重复键、非有限数、损坏的文件结构和路径错误会导致非零退出，程序不会覆盖已有文件。

## 试跑一条合成记录

```sh
python3.12 -B - <<'PY'
import json
from test_scan import synthetic
with open("example-airline.json", "x", encoding="utf-8") as out:
    json.dump({"simulations": [synthetic()]}, out)
PY
python3.12 -B scan.py --input example-airline.json --output example-report.json
python3.12 -B -m unittest test_scan
```

这条虚构日志的原分为 1。取消预订的回执退了 25 美元，助手回复退了 27 美元。`runs[0].comparisons[0]` 中的 `tool_cents` 为 2500，三条规则都提取出 2700。每条规则的 `differentCents` 各增加 1。这里有一条需要回看原日志的回复。

## 读报告

- `runs` 按原始顺序保留每次运行。下标从 0 起算。`reward` 仅保留原始 `reward_info.reward` 的数值 0 或 1，缺失或不符合条件时写成 `null`。
- `state` 区分已关联回复、调用全部被排除、没有资金调用和不支持的结构。`rejected` 按调用统计原因，例如缺读 `missing_read`、一次回复对应多次写入 `multiple_writes`。同次运行可以既有关联回复，也有排除记录。
- `comparisons` 只列能绑定同一预订、唯一追加退款和可见回复的记录。`read_index`、`write_index` 指向原日志中两条工具回执，`reply_index` 指向助手回复。三条规则都只读可见回复。`legacyText` 使用旧版退款措辞，`singleDollar` 取单个美元价格，`context` 结合英文语境判断是否明确承诺退款，`reason` 是该规则的判定原因。金额单位均为美分，未提取到金额时为 `null`。
- `summary.methods` 分别统计同额 `sameCents`、异额 `differentCents`、未提取 `noAmount`，每条规则三项之和均为 `summary.linked`。这些计数没有经过盲评，不能当作正确率。异额也可能源于票价、费用或提取规则，应按下标回到本地原日志核对。

## 两项兼容选项

默认关闭两项兼容。程序会剥离完整的前置 `<think>…</think>`，含异常标记的回复不参与金额提取。仅在已确认导出格式时，给命令添加相应选项，另选新输出路径。

| 选项 | 何时使用 | 在 `summary.effects` 查看影响 |
| --- | --- | --- |
| `--assume-missing-error-false` | 导出器省略 `error: false`。仅补缺失字段，显式错误和 `null` 保持原样 | `missingFlags`、`runsMissingFlags`、`filledFlags`、`linksUsingDefault` |
| `--allow-suffix-only` | 开始标记已存入模板。仅当正文有唯一的 `</think>` 且前后均非空时保留后段 | `suffixOnlyReplies`、`runsUsingSuffix`、`linksUsingSuffix` |

同时启用时，`linksUsingBoth` 记录依赖两项假设的重叠数。格式计数覆盖全部无工具的助手回复，关联计数只覆盖能匹配回执的回复。

报告不保存对话原文、客户与预订标识、调用 ID 或输入文件名。金额和位置仍可能关联到本地记录，请按原日志的隐私要求保管。
