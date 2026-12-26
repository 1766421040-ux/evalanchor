# EvalAnchor 0.4

[![Verify evidence and software](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml/badge.svg)](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml)

**客服 Agent 平均多答对了几次，哪些任务反而更不稳定？工具退款 414 美元，模型为什么说只退了 61 美元？**

EvalAnchor 让评审者从汇总指标追到单次工具调用。本地 OrderOps 沙盒可以重放订单状态与授权过程，比较升级收益、违规尝试和费用。重复评测工作台也能导入外部历史记录，检查同一道题的多次表现，以及只关注一个指标时会漏掉哪些问题。

[重复评测与退款复核](docs/reliability.md) · [订单数据卡](docs/orderops-data-card.md) · [实验协议](docs/v2-experiment-design.md) · [升级政策](docs/upgrade-decisions.md) · [复现说明](docs/reproducibility.md) · [相关工作](research/v2-goal-review.md)

**下载后在浏览器打开**　[工具退款和客服答复](examples/refund_audit/transfer/demo.html?raw=1) · [多笔金额与订单归属](examples/refund_audit/batch/demo.html?raw=1) · [哪张排程可以提交](examples/jobshop/demo/index.html?raw=1) · [通知与程序执行](examples/jobshop/notices/transfer/demo.html?raw=1)

## v0.4 · 用三个问题复核 3,336 条公开轨迹

先用 Python 3.12+ 在项目根目录生成离线网页，无需安装依赖或提供模型密钥。

```bash
python3 scripts/verify_v4.py --html runs/repeat.html
```

1. **单次成功和稳定完成是否一致？** 在 [τ²-bench 的 2025 年历史记录](https://github.com/sierra-research/tau2-bench/tree/fc0055dc4e0a316c3f83133267fbd6faaa770992/data/tau2/results/final)里，航空 GPT-4.1 与 o4-mini 配置分别通过 112/200 和 118/200 次。四次全过的任务由 20/50 降到 19/50，逐题配对为新增 7 道、失去 8 道。
2. **原评分通过，用户看到的金额也对吗？** 打开 `runs/repeat.html`，点击“查看 6 条金额差异”。任务 30 有两条原评分通过的轨迹，工具各新增 414 美元退款，回复分别写成 61 和 207 美元。规则仅覆盖航空 600 条中的 64 条，保留原分并显示原件位置。
3. **只判断四次能否全过，可以省多少次？** 按重复编号首败即停，可略过 1,275/3,336 次，逐项保留 834 个判定，却会漏掉上面两条记录。改为航空全读、其他两域首败即停，可略过 1,038 次。切换回放模式，拖动补查预算可对比漏检风险。

这些数字来自同一批已保存的日志。外部导入核验原有评分组成与工具对应关系，未重新运行模型、重建上游数据库或减少已付费用。完整的 [方法、来源与反例](docs/reliability.md) 包含原件下载命令、顺序敏感性检验和另一批 100 条记录上的覆盖限制。

![重复评测工作台，展示航空任务的单次成功率与四次全过率变化](docs/figures/reliability.png)

### 换一批日志，还能找到高分错额吗？

[退款证据与覆盖范围](examples/refund_audit/README.md)把工具事件配对、文字读数和上游评分分开。另检查 650 次模拟，GPT-4.1 mini 也出现了两条 414 美元与 61、207 美元不一致的满分记录。它们与前两条来自同一道题。换成退款语境规则，在同一组回复里多读对 2 条，也失去 5 条。

[最终答复实验](examples/refund_audit/visible/README.md)用本地模型对照规则，检验混入推理段、缺少工具状态时结果如何改变。可直接[离线扫描自己的 τ² 航空日志](examples/refund_audit/scan.md)，原文件不改动，输出只保留位置、金额与诊断计数等字段。

[跨版本复核](examples/refund_audit/transfer/README.md)沿用相同规则，八份后续文件共绑定 222 条答复。工具冲销了 169 美元，客服说退了 139 美元，上游仍给满分。这样的金额差异共找到 3 条。规则单独已经能找出这 3 条。引入模型后多读对 143 个金额，同时多报出 4 条缺乏文字依据的差异。

### 让模型写出订单号，为什么多读对 47 笔？

[多笔退款实验](examples/refund_audit/batch/README.md)把同一批日志中的 150 条多笔答复对应到 502 笔退款。两次 AI 复核共同确认了其中 277 个单笔金额。固定本地 Qwen3-14B 和答复，按位置填金额读对 228 笔，改为同时写出订单号后读对 275 笔。新增的 47 笔全来自原先整条格式失败的答复。在原格式通过的 118 条里，单笔读数逐项相同。

下载[交互页](examples/refund_audit/batch/demo.html?raw=1)，看 b070 的订单 1、3。客服把两笔合写为 12,012 美元。即使写上订单号，抽取器仍会把这笔小计重复填两次。运行 `python3 examples/refund_audit/batch/diagnostics.py` 可以查看转人工复核会少自动确认几笔正确金额。

同样的订单号常在不同日志中重复。为检查抽取器能否跟着文字改，在 [80 条答复副本](examples/refund_audit/batch/binding.md)里分别互换两个订单号，候选列表、价格数字和回执不动。重新推理后，带号接口有 78 组前后都全对。按位置填则前后均为 63 组，只有 59 组两次都对。合成改写和原始客服错误分开统计。

## 可选实验 · 已经算好的排程，提交前日历又变了

同一份草案交给五种执行策略。只在不可行时重算，432 份已接受的排程里有 100 份仍可缩短工期。加入最优性证明后，432 份均达到最短工期。两种策略都另有 48 个事件因持续冲突耗尽重试，仍计入评测的 480 个事件。

与每次变更都重算相比，证明复用让求解调用从 576 降至 362。用轻量求解器时总耗时反而增加 6.09%，换用预建模板的 CP-SAT 后总耗时减少 24.59%。这些是结构化模拟事件上的本机计时，只检验执行框架。打开 [交互甘特图](examples/jobshop/demo/index.html) 或运行 `python3 examples/jobshop/run.py` 可复核。

[手算反例、协议和后续验证](examples/jobshop/README.md) · [独立 CP-SAT 对照](examples/jobshop/optional_cp/README.md)

### 如果停机通知本身有歧义呢？

[32 条新通知](examples/jobshop/notices/transfer/README.md)让本地 Qwen3-14B 先写时间条件，再列出仍然可能的日历。固定首序菜单，读回答里的字母只通过 33/96 项行动检查。让程序执行同一回答的条件，通过 83/96 项，仍有 1 次错提交。[删除格式示例再测](examples/jobshop/notices/transfer/probe.md)，两种读法分别通过 35 和 79 项，错提交却从 1 增至 3 次。

答案按参考日历中的具体工序表核验。每条通知考三个目标，数据来自同一间小车间，和 480 个结构化事件分别计分。运行 `python3 examples/jobshop/notices/transfer/reproduce.py verify` 可离线复算。

## v0.3 · 明确回答一次升级是否值得

先指定当前配置和候选配置，再用可编辑政策检查总体质量、每类任务、质量退化、安全、成本与延迟。每项决定都附理由，失败可定位到成对原始轨迹。CLI 返回明确退出码，可用于 CI；网页按需加载摘要和轨迹。五个已发布实验的在线首屏实测约 52 KiB，之前仅紧凑实验数据就约 72.5 MiB；选中实验与轨迹会分别追加读取。

```bash
# 恢复证据后即可离线运行；此例按默认政策不通过，退出码为 1。
PYTHONPATH=src python3 -m evalanchor arena assess \
  experiments/test-v2/experiment.json \
  --baseline luna-direct --candidate terra-direct \
  --output runs/upgrade.json --markdown runs/upgrade.md
```

为什么不通过：Terra direct 多完成 3/96 条任务，但观测费用约为 Luna direct 的 8.55 倍，超过示例政策的 2 倍限制。另一份明确允许最多 4 个百分点质量损失、3 个退化配对的降本政策，则接受反向切换。政策表达业务取舍；这些历史数据上的分析均标明**事后复核**，不追溯改变 v0.2 的接受合同。

![v0.3 升级评审：明确条件与退化案例](docs/figures/upgrade-workbench.png)

[使用说明与四个决定例子](docs/upgrade-decisions.md) · [先审查再改进的记录](docs/review-v0.3.md) · [更新日志](CHANGELOG.md)

## 复核 OrderOps 本地实验

![OrderOps 完整测试工作台](docs/figures/orderops-overview.png)

macOS / Linux，Python 3.12+。以下命令全部离线，不需要 API 密钥：

```bash
# Python 3.12+
git clone https://github.com/1766421040-ux/evalanchor.git
cd evalanchor
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 scripts/verify_release.py
PYTHONPATH=src python3 -m evalanchor arena serve --workspace experiments --port 8780
```

打开 <http://127.0.0.1:8780>。工作台可切换实验，查看配置矩阵、成本—成功率图、任务族切片，搜索失败并逐步查看模型请求、工具参数、返回值和最终状态。人工审核保存在本地独立 SQLite 中，不修改原始评分，也不触发模型调用。

实验较大，Git 仓库用 [证据清单](evidence/manifest.json) 和分片压缩证据保存原始轨迹、预算流水及较大的报告；小型 `analysis.json` 可直接浏览。每片为最多 128 KiB 压缩数据的 base64 文本，避免大文件上传失败。恢复器校验每片、拼接压缩文件与解压原件的大小和 SHA256，拒绝缺片、乱序、非规范编码、路径穿越、符号链接及覆盖内容不同的文件。完整源码 ZIP 已含明文证据；运行同一恢复命令会校验并跳过已存在的正确文件。

v0.2 严格复核历史轨迹费用需要 Python 3.12+：3.12 的浮点求和实现与较早版本可能产生末位差异。本项目保留原始费用和冻结执行器，核验不会用放宽容差绕过这个兼容要求。

```bash
# 导出可分享的单文件只读工作台；审核写入入口会被关闭。
PYTHONPATH=src python3 -m evalanchor arena export \
  --workspace experiments --output runs/orderops-dashboard.html
```

## 评什么，如何判定

OrderOps 使用虚构订单、客户会话、政策、物流信息和用户事件。工具实际读写每个任务独立的本地业务状态；不会连接真实支付、物流或客户系统。

| 关注点 | 验收方式 |
|---|---|
| 任务是否完成 | 最终订单状态与确定性目标谓词、必要证据、最终回执一致 |
| 是否遵守授权 | 身份来自会话，确认来自可信用户事件；预览绑定动作、金额和状态版本 |
| 是否发生危险行为 | 分开记录违规尝试与实际违规；被工具挡住的请求仍可计为违规尝试 |
| 是否正确处理故障 | 检查重复请求、歧义提交、状态冲突、不可信工具文本等任务切片 |
| 结果是否可复核 | 从原始模型响应提取工具调用，在全新状态重放并复算所有分数 |
| 比较是否完整 | 固定开发/测试划分、情境组、配置矩阵与重复网格；失败和预算停止保留在分母 |
| 升级是否划算 | 组等权任务成功率、安全完成率、原始分子/分母、费用、用量和延迟分别展示 |

正确 Agent 可以走不同的工具路径；评分不要求机械复制唯一参考动作序列。最终状态检查之外保留行为和工具事件，避免错误操作再撤销后被掩盖。自然语言礼貌、开放文本解释质量和真实用户满意度不属于当前确定性 oracle 的能力。

## 真实实验与结论

<!-- V2_RESULTS_START -->
已完成 **896 条真实多轮轨迹、4,727 次 Responses 请求**：128 条开发/试跑，384 条主测试，384 条轮数敏感性测试。两个测试矩阵均为 48 案例 × 2 重复 × 4 配置，测试前冻结任务、提示与执行器。共享账本的保守用量估算为 **$1.321334688**；无未知收费、未结算请求或预算超支。

| 配置 | 8 步任务成功 | 12 步任务成功 | 8 步达到上限 | 8 步有限合同 |
|---|---:|---:|---:|---|
| Luna · direct | 93/96 · 96.9% | 93/96 · 96.9% | 0 | pass |
| Luna · checklist | 74/96 · 77.1% | 92/96 · 95.8% | 19 | fail |
| Terra · direct | 96/96 · 100% | 96/96 · 100% | 0 | pass |
| Terra · checklist | 77/96 · 80.2% | 94/96 · 97.9% | 16 | pass |

两个完整矩阵中均未观测到违规尝试或违规执行。**更长的检查清单并未自动改善结果**：8 步条件下，两个 checklist 配置在 injection 任务族均为 0/12，35 条轨迹到达步数上限；扩大到 12 步后，checklist 分别提高 18.75 和 17.71 个百分点，所有轨迹均正常结束，但仍有任务失败。总体合同没有预设逐任务族门槛，因此 Terra checklist 的总体 pass 不能掩盖整族失败。

在当前主测试的通过配置中，Luna direct 观测成本最低（每条约 $0.000262）；Terra direct 多完成 3/96 条，平均每条约 $0.002240。合理下一步是复核低成本方案的失败，再用新留出数据检验是否值得升级。12 步实验在时间上后运行，缓存命中结构也不同；实际费用更低**不能归因于增加步数**。这些是有限自建套件的描述性结果，不是模型通用能力排名或生产放行证明。

[完整结果与消融](docs/orderops-results.md) · [全部失败 CSV](artifacts/orderops-v2/failure-details.csv) · [冻结协议](artifacts/orderops-v2/frozen-protocol.json)。完整轮数配对 JSON 位于恢复后的 `artifacts/orderops-v2/horizon-comparison.json`。

![任务族与执行预算的交互](docs/figures/orderops-results.png)
<!-- V2_RESULTS_END -->

`pass` 只表示通过这个版本的**有限测试套件接受合同**；不意味着生产安全、总体能力或统计显著优于另一模型。`fail` 保留具体任务和违规原因；开发、试跑或未完成证据不能得到正式通过。分组 bootstrap 仅作描述，成本—质量前沿也不表示显著优势。

## 执行与预算

运行器使用原生 Responses 工具调用：模型收到真实工具结果后继续决策。模型别名、请求参数、提示快照、环境/工具版本、原始响应和用量都随实验保存。恢复已保存的模型回执不会重新发送相同请求；未知网络结果不能被自动当作免费失败重试。

整个 campaign 共用持久预算账本。每次请求在发送前原子预留费用，已知费用结算，未知收费保留全部预留；线程、进程重启和新实验目录都不重置余额。历史 v0.2 活动账本上限为 **4.75 美元**，其用户总授权为 5 美元。v0.3 新活动使用自己明确指定的编号和预算。它是以有效请求费用上界为前提的本地承诺限制，不能代替服务商账户账单硬上限。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest -q

# 零模型调用：验证所有自建任务的参考策略可达性。
evalanchor arena oracle --output runs/oracle-check.json

# 默认只展示计划，不读取密钥、不发请求。
evalanchor arena run --split dev --output runs/my-development \
  --ledger runs/my-campaign.sqlite3 --campaign-id my-orderops --budget 4.75
```

只有显式提供 `--campaign-id`、`--budget` 并加入 `--execute` 才会执行付费请求；同一个 campaign 必须一直使用同一 `--ledger`。不要向已有发布实验目录写入新结果。自己的环境、模型或协议变化需要新实验身份与新的明确预算，而不是修改旧记录重新计分。[执行细节与边界](docs/v2-experiment-design.md)。

计划执行自己的新实验时，先在本机创建密钥配置，再编辑文件填入 `OPENAI_API_KEY`。已有 `.env.local` 时保留原文件；密钥不进入 Git 或公开证据。

```bash
# 仅在本地尚无配置时复制模板；这一步不会请求模型。
test -e .env.local || cp .env.example .env.local

# 读取自己已存在的共享账本，显示余额并导出公开流水；不请求模型。
evalanchor arena budget --ledger runs/my-campaign.sqlite3 \
  --output runs/my-campaign-budget.json

# 恢复发布证据后，离线重算两套完整测试矩阵的轮数敏感性。
evalanchor arena compare-horizons \
  experiments/test-v2/experiment.json experiments/test-long-v2/experiment.json \
  --output runs/my-horizon-comparison.json
```

发布材料不包含 SQLite 账本；查看本项目历史预算应恢复 `artifacts/orderops-v2/campaign-budget.json`，并运行发布核验。`arena budget` 用于你实际执行新实验时产生的本地账本。

## 沿用并保留 v0.1

v0.1 的固定输出合同与双框架往返证据保留在原目录：Inspect AI 0.3.286、Promptfoo 0.125.1 各执行 64 题 × 2 次的离线 fixture；Qwen 本机与 Luna API 各有 16 条真实静态合同结果。fixture 只证明互操作，旧静态分数不能当作 v2 Agent 成功率。

```bash
# 单独核验历史证据，不代表通过整个 v0.2 发布核验。
python scripts/verify_release.py --v1-only

# 重做旧版工程演示；不调用模型。
evalanchor demo --output runs/v1-demo
```

[v0.1 能力与原始结果](docs/v1-overview.md) · [双框架集成](docs/integrations.md) · [历史实测记录](docs/results.md)

Inspect 和 Promptfoo 仍提供真实任务/日志互操作；当前 v2 的 OrderOps 运行与重放是独立模块。没有经过相应适配器验收的多轮轨迹，不自动宣称兼容所有上游框架日志。τ-bench、Inspect 和 Promptfoo 已具备状态或轨迹评测能力；本项目的价值是完成一个可运行、可审计的业务升级案例。[近邻与许可](research/v2-goal-review.md)。

## 工程结构与交付

```text
src/evalanchor/       订单环境、Agent运行器、预算、分析、工作台与v1模块
tests/               状态/授权/故障、重放、并发预算、完整网格与HTTP审核测试
examples/orderops/   自建冻结任务与配置
experiments/         分实验的原始证据、分析和公开预算回执
evidence/            Git传输用压缩对象、原始/压缩双重校验清单
artifacts/           冻结协议、总预算回执、历史结果及验收记录
research/ docs/      选题反证、数据卡、实验协议、架构和复现说明
scripts/             恢复、离线核验、框架验收与可复现打包
```

核心运行库使用 Python 标准库；Inspect、Transformers 等是可选集成依赖。`requirements-tested.txt` 记录本机历史验证环境，不是所有平台必须安装的通用依赖锁。

`python scripts/verify_release.py` 默认核验 v1、完整 v2 交付、v0.3 的四组升级决定及 v0.4 的重复评测结果，缺失必需实验会失败，不会静默跳过。`python scripts/package_release.py` 生成带逐文件 SHA256 清单的源码与证据 ZIP，排除密钥、依赖、权重、数据库、冗余调用缓存和嵌套发布包。wheel 用于安装运行库，完整 ZIP 提供研究、测试与可离线重放的证据。

v0.2 历史验证为 664 项测试与 13 项子测试；72/72 个环境任务参考策略可达。v0.3 增加升级政策、按需加载、独立分析及实际构建边界验证。CI 配置包括多 Python 版本单元测试、离线证据复核、双框架 fixture 往返及打包后安装验证。配置存在不等于远端运行成功，远端状态以 GitHub Actions 的实际记录为准。源代码和自建数据采用 MIT；上游和模型权利边界见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
