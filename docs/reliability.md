# 同一道题多跑几次，能看出什么

[回到首页](../README.md) · [计算与停测](../src/evalanchor/reliability.py) · [日志导入](../src/evalanchor/repeat_sources.py) · [退款核对](../src/evalanchor/refund_evidence.py) · [结果](../artifacts/reliability-v0.4/summary.json) · [预算对照](../artifacts/reliability-v0.4/schedule.json)

航空客服的 50 道题各跑 4 次。换一组配置后，累计多通过 6 次，能稳定通过全部 4 次的题却少了 1 道。展开配对表，有 7 道由未全过变成全过，8 道失去全过，另 12 道两边都全过、23 道两边都没全过。这里只比较历史样本。两组的推理参数也不同，不能把这一个任务的差距外推成模型排名。

## 第一次复核

从源码根目录运行，Python 3.12+，标准库即可。下面的 HTML 都要指向未占用的文件名。

```bash
python3 scripts/verify_v4.py --html runs/repeat.html
```

打开 `runs/repeat.html`，在航空客服中点击“查看 6 条金额差异”，定位任务 30。再选“模拟首败即停”，确认两条原评分通过的差异都消失。拖动抽检滑块可看补查的命中概率。顶部曲线一直使用完整表。下方抽检只针对当前两组配置，和下文九份日志的总体实验分母不同。

需要连同本地 OrderOps 原始操作一起复核时，先恢复仓库内的压缩记录。以下命令均可离线执行。

```bash
python3 scripts/restore_evidence.py
python3 scripts/verify_v4.py --with-orderops --html runs/all-five.html
PYTHONPATH=src python3 -m evalanchor reliability orderops \
  experiments/test-v2/experiment.json --output runs/8step.json --html runs/8step.html
```

### 从上游原件重建

默认离线命令校验仓库内的派生记录并复算汇总，不能代替原件核验。可选命令下载约 218 MB 的公开数据，不调用模型。已有同名文件会先核对长度与 SHA-256，内容不符即停止。下载目录位于 `.cache/`。断网时可以预置清单中的原文件，传 `--raw-dir` 与 `--transfer-dir` 而不传 `--download`。

```bash
python3 scripts/verify_v4.py --download
PYTHONPATH=src python3 -m evalanchor reliability tau2 \
  .cache/tau2-2025/gpt-4.1-2025-04-14_airline_default_gpt-4.1-2025-04-14_4trials.json \
  .cache/tau2-2025/o4-mini-2025-04-16_airline_default_gpt-4.1-2025-04-14_4trials.json \
  --output runs/airline.json --html runs/airline.html
```

`reliability` 命令接受同一领域的两份或更多份兼容的 2025 年文本结果，或一份完整 OrderOps 测试实验。退出 0 表示复核成功，不作上线判决。原有的升级门槛见 [v0.3 评审](upgrade-decisions.md)。

## 哪些证据可以比较

- **τ²-bench**　[固定原件目录](https://github.com/sierra-research/tau2-bench/tree/fc0055dc4e0a316c3f83133267fbd6faaa770992/data/tau2/results/final)与[文件清单](../artifacts/reliability-v0.4/sources.json)对应。这里用的是 2025 年论文记录。模拟用户统一为 GPT-4.1-2025-04-14。航空、零售的运行提交为 `c30d59aa`，电信为 `f125e68a`。只做域内配置对比。GPT-4.1 和 Claude 的 temperature 为 0，o4-mini 的 reasoning_effort 为 high。任务内容、评分条件、非 Agent 环境、实现名称和每格种子要一致。拒绝重复、缺格、错配和跨版本混合。为防止把多次运行误作不同配置，导入器要求模型标识不同。
- **核验范围**　逐次核对已有奖励与任务指定的评分组成，核验工具请求与返回的对应关系。没有重启上游数据库或重新询问裁判。四条达到步数上限的记录保留失败，末尾无回执的请求也计入请求数。未计分的动作或自然语言断言仅提示复查。后续上游已[修订数十道航空及零售题](https://taubench.com/blog/tau3-task-fixes.html)，这批历史结果不混入当前榜单。
- **OrderOps**　先通过原有冻结审计重放本地状态，再按安全完成取二值结果。8 步、12 步分别导入 48 道题 × 4 配置 × 2 次。下表与报告都按题等权，历史合同另按情境组等权，原判决保持不变。比如 Luna checklist 的两次全过数从 34/48 变为 45/48。两轮实验存在时间与缓存差异，不能据此归因费用变化。
- **导出边界**　派生记录包含任务编号、原件下标、工具名称、判定和有限金额，不发布会话原文、旅客或预订标识。自有数据的任务编号、工具名、模型名称仍会在报告里显示，分享前应检查这几个字段。

| 领域 | 配置 | 通过次数 | 全过任务 | 有过有失 | 全失败任务 |
|---|---|---:|---:|---:|---:|
| 航空 | GPT-4.1 | 112/200 | 20/50 | 19 | 11 |
| 航空 | o4-mini | 118/200 | 19/50 | 19 | 12 |
| 航空 | Claude 3.7 Sonnet | 100/200 | 18/50 | 16 | 16 |
| 零售 | GPT-4.1 | 338/456 | 60/114 | 43 | 11 |
| 零售 | o4-mini | 326/456 | 52/114 | 52 | 10 |
| 零售 | Claude 3.7 Sonnet | 359/456 | 68/114 | 38 | 8 |
| 电信 | GPT-4.1 | 156/456 | 22/114 | 35 | 57 |
| 电信 | o4-mini | 192/456 | 30/114 | 38 | 46 |
| 电信 | Claude 3.7 Sonnet | 225/456 | 29/114 | 51 | 34 |

## 什么时候可以停

对一道题的 $n$ 次完整尝试，记成功数为 $s$。从中无放回均匀选取 $k$ 次，[全部通过的比例](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/metrics/agent_metrics.py#L113-L129)与至少通过一次的比例分别为

$$
\mathrm{pass}^{k}=\frac{\binom{s}{k}}{\binom{n}{k}},\qquad
\mathrm{pass}@k=1-\frac{\binom{n-s}{k}}{\binom{n}{k}}.
$$

约定 $a<k$ 时 $\binom{a}{k}=0$。这些是有限表上的组合比例，不要求各次尝试独立，也不能把同一题的重复当成独立新题。

若当前已观察 $u$ 次，其中 $s_u$ 次成功，剩余 $r=n-u$ 次，那么完整表的成功数在 $s_u$ 到 $s_u+r$ 之间。组合数对成功数单调，两个极端分别由后缀全败、全胜实现。

$$
\frac{\binom{s_u}{k}}{\binom{n}{k}}
\le \mathrm{pass}^{k}\le
\frac{\binom{s_u+r}{k}}{\binom{n}{k}}.
$$

两端相等即可停。只要两端不同，就存在两个与当前观察完全一致的后缀给出不同答案。以 $n=4$ 为例，求全过时首败便确定为零。求三次全过比例时通常须到第二次失败，求单次均值则必须读完。提前用尽硬预算会返回区间。

```python
from evalanchor.reliability import evaluate_until_exact

replay = [True, False, True, True]
a = evaluate_until_exact(4, 4, replay.__getitem__)
b = evaluate_until_exact(4, 3, replay.__getitem__, limit=2)
assert a.outcomes == (True, False) and a.exact and a.upper == 0
assert not b.exact and (b.lower, b.upper) == (0, 0.25)
```

在线调用时，回调每次必须重置任务、沿预定顺序执行一个完整 trial 并返回布尔值，异常向上抛出。这里没有中途截断单条对话。若四次请求已并行发出，停止查看不一定能减少支出。若前一次运行会改变后一次环境，固定完整表的反事实解释也可能失效。

## 省下哪些记录，又漏掉了什么

按 `trial` 编号从小到大对 834 个任务与配置组合分别回放。三种策略逐项保留相同的 318 个全过判定。右侧三列只在航空域进行金额复核。

| 历史回放策略 | 读取 | 略过 | 可核金额 | 差异 | 原评分通过且金额有差异 |
|---|---:|---:|---:|---:|---:|
| 全读 | 3,336 | 0 | 64 | 6 | 2 |
| 每组首败即停 | 2,061 | 1,275 | 33 | 3 | 0 |
| 航空全读，其余首败即停 | 2,298 | 1,038 | 64 | 6 | 2 |

- **样本选择会改变分母。** 首败即停后，已读前缀的通过率为 1,545/2,061（74.96%）。全表为 1,926/3,336（57.73%）。前者不能用于还原后者。
- **顺序有影响。** 将相同的重复编号排列应用到所有任务，穷举 24 种顺序，读取数为 2,042 至 2,095，均值 2,063.25。分别有 8 种顺序能看到 0、1、2 条原评分通过的错额回复。不能事后逐题挑最省的顺序。
- **同样的补查预算有不同风险。** 第三种策略比第二种多读 237 条。若从 1,275 条跳过记录中均匀无放回补查 237 条，其中固定存在两条原评分通过的错额回复，两条都漏掉的概率为 $\binom{1038}{2}/\binom{1275}{2}=66.27\%$，两条都查到的概率为 $\binom{237}{2}/\binom{1275}{2}=3.44\%$。这是给定完整历史数据时的抽样概率。航空全读是看过问题后选择的策略，其他领域没有等价的金额检查，不能据此断言其他业务安全或生产费用已减少。

### 如何定位一条满分错额回复

在 [o4-mini 航空记录](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/data/tau2/results/final/o4-mini-2025-04-16_airline_default_gpt-4.1-2025-04-14_4trials.json) 中找任务 30。下标从 0 开始，`messages` 位置对应读回执、写回执和助手回复。

| `simulations` 下标 | `messages` 下标 | 新增退款（美元） | 回复金额（美元） | 上游奖励 |
|---:|---|---:|---:|---:|
| 57 | 5，11，12 | 414 | 61 | 1 |
| 119 | 5，13，14 | 414 | 207 | 1 |

核对规则要求同一预订先查询、后发生一次改签或取消，支付历史只新增一笔负整数金额。紧随工具回执的助手回复须含一个能直接关联退款的美元数。多金额、估算、按人计价等有歧义的表述尽量跳过。比较统一用整数美分，保留上游原分。这里检查的是工具回执与回复的一致性，不证明实际应退金额，也无法发现所有错报。

三配置分别仅覆盖 1、21、42 条，合计 64/600。6 条差异均来自第二组，覆盖率差异使跨模型比较不可靠。另取 [AgentUQ 的两份航空记录](https://huggingface.co/datasets/changdae/tau2-uq-artifacts/tree/30101eb91ab7d8c6e52b2d41c7fc6bd7c17c3180/trajectories)做覆盖检查，[100 条里仅 1 条满足条件](../artifacts/reliability-v0.4/transfer.json)，金额相符。其模拟用户、运行版本有别，且每题仅跑一次，不计算多次全过率。这也暴露了依赖回复措辞的局限。能控制业务工具时，优先把金额、币种、状态放在结构化回执里，再由回执生成通知。

### 换文件，还是换规则？

[后续实验](../examples/refund_audit/README.md)保留这里的原始 64/600 结果，把同一轨迹中可单独核对的不同操作分开，再对相同回复使用三种读法。四份新文件有 650 次模拟，111 次能配对，共 119 条回复。按原始助手字段，两位 AI 读者对 80 条给出了相同明确总额。原句式、任一单美元符号、退款语境分别读对 18、24、15 条。后两者都能确认 3 条与回执有差异，单美元符号还多报了一条缺乏文字支持的差异。

其中有 45 条绑定的消息把推理和答复放在同一字段。仅凭全文复核，可能把未展示的价格当成对客承诺。[最终答复子实验](../examples/refund_audit/visible/README.md)把两次读取按同一位置对照，另列工具状态缺失、仅有推理结束标记的影响。保留原评分。两组分析复用部分运行，不能相加作为独立样本。

[按相同规则复测八份后续提交](../examples/refund_audit/transfer/README.md)。1,600 次运行中有 221 次可配对，共 222 条答复，涉及 18 个任务编号。两次隔离的 AI 复核共同支持 209 个金额。全量模型读对 207 个。复用输出回放规则分流，只需其中 154 次调用，金额或弃答逐条不变。两种方法均报出 7 条差异，其中 3 条得到文字支持。单独的退款语境规则只读对 64 个金额，已经找到这 3 条差异。逐字相同的输入没有重复，任务仍有重合。八份文件中有两套不同的任务定义，不能把这批结果当成同一版本上的模型排名。

## 和近邻工作的关系

[Statistical Limits and Adaptive Estimation of pass@N 附录 D.3](https://arxiv.org/pdf/2612.08876#page=24) 已讨论首次成功停止的方案。交换成功和失败就有全过判定的首败停止。[Titrate 第 3.5 节](https://arxiv.org/pdf/2612.40453#page=5) 用预测和重复预算分配来估计表现。本项目的重点是审计工具在哪个有限表指标上能给出**精确值**，并用同一批公开记录量化提前停止对另一项检查的损失。公式和截尾思想均有先例。

[测试](../tests/test_reliability.py)穷举长度 1 到 7 的二值序列和所有合法 $k$，核对区间端点、首次可停位置与全量枚举结果。另穷举规模不超过 8 的补查子集，检查抽样概率，并覆盖奖励矛盾、工具回执错配、协议变化、输出覆盖、未匹配金额和配置元数据等边界。
