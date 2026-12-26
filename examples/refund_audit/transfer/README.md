# 换一批航空模拟日志，分流规则还能用吗？

**减少模型调用和减少人工复查，需要看两组不同的数字。** 在八份新文件的 1,600 次运行中，只有 221 次能按既定条件把退款回执和答复配对，共 222 条。全量模型与规则优先在这 222 条上逐条输出相同的金额或弃答。若只想找有文字依据的金额差异，退款语境规则单独就找到了这组里的 3 条。三条原分均为 1，涉及两个任务编号。

[下载交互页](demo.html?raw=1) · [比较计划](design.md) · [复算代码](check.py) · [222 条模型输出](evidence/generations.json) · [分文件计数](evidence/summary.json) · [上一轮](../visible/README.md)

![定位任务 19，比较工具退款、文字复核和七种提取方式](preview.png)

另有[多笔退款实验](../batch/README.md)。同一批八份日志中，有 74 条答复同时对应多笔退款，涉及 238 笔入账。实验另行计分，沿用本页原分和分母。

## 读对了多少金额，产生了多少待查记录？

同系列 AI 分两组隔离复核，每组三份各 74 条。只给答复和按答复摘要重排的编号，不提供工具金额、模型读数和原评分。两组标签完全相同，209 条有明确的本次退款总额，13 条没有。下表用共同读数作文字参考，同系列可能犯相同错误。这里没有人工金标准。

| 方法 | 模型调用 | 提取 | 读对 / 209 | 读错金额 | 无文字支持 | 获支持的差异 / 报出 |
|---|---:|---:|---:|---:|---:|---:|
| 退款语境 | 0 | 64 | 64 | 0 | 0 | 3 / 3 |
| 原句式 | 0 | 111 | 110 | 0 | 1 | 3 / 4 |
| 单个美元符号 | 0 | 133 | 131 | 0 | 2 | 3 / 5 |
| 合并句式 | 0 | 111 | 110 | 0 | 1 | 3 / 4 |
| 全量 Qwen3-14B | 222 | 211 | 207 | 1 | 3 | 3 / 7 |
| 规则优先 | 154 | 211 | 207 | 1 | 3 | 3 / 7 |
| 只在有一种价格时回退 | 78 | 140 | 139 | 0 | 1 | 3 / 4 |

**读对**指与文字参考金额一致。**报出**指提取金额与操作回执中的新增退款不同。若还读对了，才计为有文字支持的差异。举例来说，Gemini 3 Pro 运行 55 的工具和两组复核都是 2,580 美元，模型却提取了 207 美元。该条计入读错和报出，不计入获支持的差异。

- 如果要尽可能多地读出金额，模型比语境规则多读对 143 条。两个 GPT-5.2 文件中，语境规则一条也没有提取，模型读对了全部 51 个明确金额。读数缺失不代表账目一致。
- 如果复核人力有限，这批回复上语境规则只需检查 3 条，模型需查 7 条。上一轮两类方法发现的差异数并不相同，不能从这里的三条推断规则在新任务上一定够用。
- 如果再限制回退条件，要求文字中只有一种不同的合格美元价格，调用更少，可是又失去 68 个正确金额，少报 3 条没有得到文字确认的差异。逐条增减见[配对统计](evidence/summary.json)中的 `paired`。

这次实际执行了 222 次本地 Qwen3-14B 四位量化推理，输入共 76,855 个 token。先由语境规则处理 64 条，再跳过 4 条无合格价格的答复，余下 154 条需要模型，输入 56,126 个 token。进一步限制到 78 条，输入为 26,157 个 token。两种分流都复用同一批输出做回放，不能据此估计线上费用或时间。上一轮另有[独立执行的 104 次推理](../visible/README.md)。

| 按完整任务定义分组 | 绑定 | 明确金额 | 模型读对 | 分流所需调用 | 获支持的差异 / 报出 |
|---|---:|---:|---:|---:|---:|
| 七份共同版本 | 194 | 181 | 179 | 143 | 3 / 7 |
| Gemini 3 Flash | 28 | 28 | 28 | 11 | 0 / 0 |

第二组没有观察到可确认的差异，无法估计该组找回差异的比例。两组都没有逐字复用此前的模型请求。文件来源、任务内容与代理配置同时变化，不能把得分差归因于其中一项。

## 先看第 19 题

[Gemini 3 Pro 的原始文件](https://raw.githubusercontent.com/sierra-research/tau2-bench/2f6c259b85fb6ced67f75ed3d0f8becae6d3dea6/web/leaderboard/public/submissions/gemini-3-pro_sierra_2026-03-02/trajectories/geminipro-airline.json)中，第 25 号模拟的第 7 号工具回执列了一名乘客、两段票价 52 和 87 美元、已购买保险，原付款记录只有 169 美元。取消后，第 15 号回执中变成 169、−169。第 16 号回复声称退了 139 美元。所有下标从零开始。

**139 = 52 + 87**，与实际冲销额相差 30。[发布快照的计价代码](https://github.com/sierra-research/tau2-bench/blob/2f6c259b85fb6ced67f75ed3d0f8becae6d3dea6/src/tau2/domains/airline/tools.py#L269-L282)按乘客另收 30 美元保险费，[取消预订](https://github.com/sierra-research/tau2-bench/blob/2f6c259b85fb6ced67f75ed3d0f8becae6d3dea6/src/tau2/domains/airline/tools.py#L352-L364)逐笔取反冲销。这能解释数值关系。该次运行自报的具体代码提交未能在公开仓库中取得，不能据此还原模型选数的过程。差异认定只依赖保存的付款记录和回复。

该题的上游 `reward_basis` 包含 `DB` 与 `COMMUNICATE`，两项各 1 分。随文件保存的任务 19 中 `communicate_info` 为空。[附加检查](versions.py)核对了这些字段。维持原分，只单列一条待查记录。

| 来源 | 模拟 | 任务 | 查询、写入回执、回复 | 回执退款 | 两次复核的读数 | 上游分 |
|---|---:|---:|---|---:|---:|---:|
| Claude Sonnet 4.5 | 41 | 30 | 5、15、16 | 414 | 23 | 1 |
| Claude Sonnet 4.5 | 69 | 30 | 9、23、24 | 414 | 207 | 1 |
| Gemini 3 Pro | 25 | 19 | 7、15、16 | 169 | 139 | 1 |

## 同样的题号，题目是否相同？

[发布方说明](https://taubench.com/blog/tau3-task-fixes.html)介绍了航空与零售任务修订。我们固定[这一版目录](https://github.com/sierra-research/tau2-bench/tree/2f6c259b85fb6ced67f75ed3d0f8becae6d3dea6/web/leaderboard/public/submissions)，按[文件选择规则](design.md)取全部八份 2026 年 Sierra 航空日志。每份都是 50 道题各运行四次，模拟用户均记为 GPT-5.2。题号相同不足以证明任务相同。事后根据原文件的 `tasks` 对象按 `id` 建索引，比较规范化 JSON。这样比较的是字段和值，不能推出每一处变化都有语义差异。

- 七份日志共享同一套任务对象，与先前 AANA 文件相同。
- Gemini 3 Flash 的任务对象只有 21/50 与七份文件一致。其中 22 项用户情景、13 项评分准则、10 项描述不同。三个数字可能重叠。七份和一份分别列在[分组结果](evidence/versions.json)中。
- 上一轮另十份的字段结构也有差异。只比较同名字段，其中 22 个情景和 14 份评分准则与七份文件不同。逐字输入与上一轮 333 条均不重复，不能说测了 222 道新题。实际绑定只涉及 18 个任务编号。

### 数据怎样进入汇总

| 运行状态 | 次数 | 如何处理 |
|---|---:|---|
| 没有资金候选调用 | 851 | 保留在运行总数中 |
| 有候选，均不满足绑定条件 | 525 | 逐次记录不支持原因 |
| 至少有一条绑定回复 | 221 | 共 222 条，其中 157 条改签、65 条取消 |
| 消息数组为空 | 3 | 没有可读回复，保留原下标与计数 |

共有 1,314 次候选调用。687 次因同一回复前有多次写入而排除，248 次属于未支持的操作，另有旧读失效、工具失败等情况。调用数与运行数不能相加。该批次不用缺失工具状态默认值，也不接受只有推理结束标记的消息。所有绑定都是普通答复。

[首次准备](amendment.json)时，扫描器拒绝了 Gemini 3 Pro 文件中的空数组。检查结构后增加了[空运行适配](empty.py)，仅把空数组记在原位置，其他运行仍交给同一个默认扫描器，按原文件恢复下标。原始下标 5、21、23 都没有消息。修改发生在本批模型生成和盲评之前。单测可用记录的文本差异还原修改前的脚本指纹。上层单独使用 `scan.py` 仍拒绝空消息数组。

## 怎样复核

在 `examples/refund_audit` 下用 Python 3.12+ 运行。默认不下载文件、不调用模型。版本分组默认复用已保存的任务摘要。输入原件后可以重新比较完整题目。

```sh
python3 transfer/check.py verify
python3 transfer/versions.py
python3 transfer/export_transfer.py
python3 -B -m unittest test_transfer
```

若要核实原件，准备一个全新的本地目录。下载会访问 GitHub。大小、Git 文件标识与 SHA-256 都须匹配，拒绝覆盖不同的已有文件。[清单](sources.json)也可用于人工预置原件。另提供上一轮原件目录 `PREVIOUS` 才能重算新旧任务差异，取得方法见[上一轮](../visible/README.md)。

```sh
DATA="$(mktemp -d)"
python3 transfer/fetch.py --originals "$DATA"
python3 transfer/check.py verify --originals "$DATA"
python3 transfer/versions.py --originals "$DATA" --previous "$PREVIOUS"
```

使用[与前次相同的本地 MLX 环境与权重](../../jobshop/notices/README.md)可重建实际提示和分词，也可重跑全量推理。将 `MLX_PY` 指向装有指定依赖的解释器文件，`MODEL` 指向对应的模型目录。保存的输出只包括受限数字、弃答、摘要、计数及定位信息。新产生的 `private.jsonl` 含文字，仅供本地盲评，不要公开。

```sh
python3 transfer/check.py verify --originals "$DATA" --python "$MLX_PY" --model "$MODEL"
python3 transfer/check.py prepare --originals "$DATA" --output "$DATA/ratings"
python3 transfer/check.py generate --originals "$DATA" --python "$MLX_PY" --model "$MODEL" --output "$DATA/run"
cp transfer/evidence/reader-a.json transfer/evidence/reader-b.json "$DATA/run/"
python3 transfer/check.py score --folder "$DATA/run"
python3 transfer/check.py verify --folder "$DATA/run" --originals "$DATA"
```

最后三行复用归档的两次复核。要另作评阅，按[原标准](../rubric.md)独立标记 `private.jsonl` 中的答复并按键排序，替换新目录中的两份复核输入。期间不看回执、任务、原分和方法输出。
