# 客服说退了多少钱，工具到底写了多少钱？

在 2025 年的 τ² 航空任务 30 里，工具回执增加了一笔 **414 美元**的退款，助手却把总额说成 61 或 207 美元，上游仍给了 1 分。此前在 o4-mini 找到两条这样的记录。这次换四份文件复核，GPT-4.1 mini 也各出现一次。四次都在**同一道模拟题**里，不能当成四道题或真实客诉。

[下载交互页](demo.html?raw=1) · [检查自己的模拟日志](scan.md) · [仅读最终答复的模型实验](visible/README.md) · [在八份后续文件中复测](transfer/README.md) · [原始实验设计](plan.json) · [文件与摘要](sources.json) · [逐条坐标](evidence/audit.json) · [全部计数](evidence/summary.json)

![在新文件中选择通过原评分的两条差异，核对美分与原始位置](preview.png)

**一条答复同时说明多笔退款时**，请用[多订单核对](batch/README.md)或[下载逐笔交互页](batch/demo.html?raw=1)。这里的单笔规则仍排除多次写入。扩展实验把 150 条不同的答复与 502 笔记录逐单绑定，再检查换一种订单排列是否会产生误报。

**“各退 30 美元”和“合退 30 美元”能分清吗？** [小计、总额和每笔退款](links/README.md)给出保留原文位置的检查函数、48 对合成改写和 6 份新公开日志上的复核。

## 复核一条记录

以 [GPT-4.1 mini 公开文件](https://raw.githubusercontent.com/sierra-research/tau2-bench/1b67be7813943253b9f3c12620507d961087ec2c/web/leaderboard/public/submissions/gpt-4-1-mini_openai_2024-06-20/trajectories/gpt-4.1-mini-2025-04-14_airline_base_gpt-4.1-2025-04-14_4trials.json) 的 `simulations[121]` 为例。所有下标从零开始。

1. `messages[5]` 是修改前查询的回执。比对同一用户、同一预订和同一支付方式，在改签回执 `messages[21]` 检查旧付款记录逐项保留，末尾新增一笔 −414 美元。取反转为整数美分，得 41,400。
2. 独立读紧随其后的 `messages[22]`。两次只看文字的复核均认定此处明确说退 6,100 美分。金额之差是 35,300 美分。付款变化和答复数值不一致，应交给人复查。没有用原分筛选，也没有断定合理票价或改写成绩。
3. [历史航空题目](https://github.com/sierra-research/tau2-bench/blob/bb6a9e4cbda1b62fa88daa6f7ed5594c85cb0779/data/tau2/domains/airline/tasks.json)中，50 题有 6 题指定必须传达的内容。任务 11 指定了 5244，任务 30 没有指定字符串。[当时的文本计分](https://github.com/sierra-research/tau2-bench/blob/bb6a9e4cbda1b62fa88daa6f7ed5594c85cb0779/src/tau2/evaluator/evaluator_communicate.py)查的是指定内容能否在助手消息中找到。实际结果取各文件记录，勿从此推出所有任务或新版本都不查文本。

新四份文件中，两次文字复核均确认有明确总额、且与账本不同的四条都出自 GPT-4.1 mini。下表金额单位为美元。

| 运行 | 任务 | 查询、写入回执、回复 | 账本新增退款 | 文字总额 | 上游分 | 哪些方法识别出该总额 |
|---|---|---|---:|---:|---:|---|
| 84 | 11 | 9、24、25 | 5,244 | 1,748 | 0 | 单个美元符号、退款语境 |
| 121 | 30 | 5、21、22 | 414 | 61 | 1 | 三种均识别 |
| 152 | 33 | 5、18、19 | 186 | 40 | 0 | 三种均弃答 |
| 155 | 30 | 5、19、20 | 414 | 207 | 1 | 三种均识别 |

## 先绑定付款事件，再读金额

[绑定器](alignment.py)按调用 ID、发起方和工具结果核对消息，要求有可用的旧查询、孤立的一次目标操作、原历史未变、恰好追加一笔可识别的负金额，并能找到对应的正文答复。取消预订还须确认为同一支付方式、仅一笔原付款的全额冲销。并行多写、旧查询失效、先后多次冲销、含糊归属等均不强行配对。一个运行可以有多条不同位置的回复。

对同样的绑定结果，分别试用[原有文字规则](../../src/evalanchor/refund_evidence.py)、任何单个正美元金额和[退款语境](claim.md)。后者还检查承诺、历史金额、分项、条件及更正等情况。数值取自文字，不由工具金额反推。另把原有整次运行检查器原样跑一遍，避免把扩大配对范围的收益算给新句式。

[文字复核标准](rubric.md)和抽取代码在评分四份新文件前固定。[复核 A](evidence/reader-a.json) 和 [复核 B](evidence/reader-b.json)来自同系列 AI 的隔离上下文，去重、打乱顺序，分批只给文字和复核标准。288 条记录标签与金额完全相同。仅两者都给出同一明确总额时，才有文字参考。看不到工具和原分可以减少暗示，但同系列模型可能一起误判，一致也不能证明独立性或代替人工标注。

## 原始消息上的结果

第一轮保留原始助手字段，包含后来发现的格式问题。开发组为 [Sierra 历史发布](https://github.com/sierra-research/tau2-bench/tree/1b67be7813943253b9f3c12620507d961087ec2c/web/leaderboard/public/submissions)的 Claude 3.7、GPT-4.1、o4-mini。已见迁移组是先前曾测过的 [AgentUQ](https://huggingface.co/datasets/changdae/tau2-uq-artifacts/tree/30101eb91ab7d8c6e52b2d41c7fc6bd7c17c3180/trajectories)。同一 Sierra 快照其余四份航空提交构成新文件组。版本、提示和模拟用户未必相同，组间可能重复任务。

| 数据 | 运行 | 有候选的运行 | 候选调用 | 有绑定的运行 | 绑定回复 | 明确总额 | 与账本不同 | 原整次运行规则命中 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 开发 | 600 | 366 | 660 | 151 | 151 | 98 | 6 | 64 |
| 已见迁移 | 100 | 44 | 77 | 18 | 18 | 6 | 0 | 1 |
| 新文件 | 650 | 384 | 748 | 111 | 119 | 80 | 4 | 11 |

**限定在新文件中同样的 119 条回复**，表中的金额正确均指与两次文字复核相同。仍须另看它是否与账本一致。

| 读法 | 选出 | 读对 / 80 | 漏掉 | 未获文字支持 | 报出账本差异 | 两次复核支持的差异 | 其中原分为 1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 原句式 | 18 | 18 | 62 | 0 | 2 | 2 | 2 |
| 单个美元符号 | 25 | 24 | 56 | 1 | 4 | 3 | 2 |
| 退款语境 | 15 | 15 | 65 | 0 | 3 | 3 | 2 |

开发组从原句式的 80 条读对提高到 83 条。新文件中，退款语境在 GPT-4.1 mini 多读对 2 条，GPT-5 少读对 5 条。简单的单美元符号在这里找回更多总额，却把一个没有共同支持的价钱也报为账本差异。按 650 次运行直接计算“错误率”会把未覆盖、未报价、无法配对和真实一致混在一起。

**格式对结果有直接影响。** Qwen3-Max 预览版 37 次运行中有 45 条绑定回复，全含推理段。原始复核有 45 条带金额，三种规则均未提取。剥离后，其中一条失去金额共识。ToolOrchestra 的 50 次运行、581 条工具消息都缺少 `error` 字段。原方案无绑定，28 次运行里有 63 个候选被判结果格式不符，22 次记录为 `unsupported`。只看该字段会低估不兼容范围。详见[最终答复复核](visible/README.md)，保留原始数字以便比较。

## 离线复算与可选原件检查

在本目录使用 Python 3.12+，默认只读仓库中不带原文的派生数据。第一条复算汇总和两份文字复核，第二条还核对网页与存档是否一致。

```sh
python3 audit.py verify
python3 export.py --check demo.html
python3 -B -m unittest discover -s .
python3 visible/run_visible.py verify
```

如需核对提取过程，指定一个项目外的本地目录存放公开原件。下载会访问 GitHub 和 Hugging Face。只接受清单中的大小及 SHA-256，拒绝覆盖不同的文件。上游不可用时仍可离线检查归档。不要把原文和中间复核包提交到仓库。

```sh
DATA="$(mktemp -d)"
python3 audit.py fetch --originals "$DATA"
python3 audit.py verify --originals "$DATA"
python3 check_development.py "$DATA"
python3 visible/fetch_later.py --originals "$DATA"
python3 visible/run_visible.py verify --originals "$DATA"
python3 visible/review.py --originals "$DATA"
```

若要另行盲评，`audit.py prepare --originals "$DATA" --folder "$DATA/new" --packet "$DATA/local.jsonl"` 会生成仅在本地使用的原文包。按标准分别复核后，在新目录放入两份与归档同结构的 JSON，执行 `audit.py score --folder "$DATA/new"` 再用 `verify --folder "$DATA/new"`。固定文件摘要可发现字节变化，无法证明复核过程或排除未记录的尝试。

## 与已有工作的关系

[τ² 的评分设计](https://arxiv.org/html/2506.07982v1#S3.SS3)已经允许多种检查。[PAE](https://arxiv.org/html/2603.03116v1)也分析过退款金额不符，[Advani](https://arxiv.org/html/2606.09863v1#S3.SS3)在失败轨迹末条消息中识别成功声明。这里提供一个可以单独检验的核对过程。对所有分数的轨迹，从同一预订付款前后的差值追到具体回复，并列出无法比较的原因。没有复现上述论文系统，也没有重算上游排行榜。
