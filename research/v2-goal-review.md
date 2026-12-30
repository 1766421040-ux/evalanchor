# OrderOps 为什么要检查交易、回执和每一次调用

模型在第七步退了 12 元，第八步又查了一次订单。步数用完了，用户还没收到退款回执。只查数据库会给这次操作满分，只看最后一条消息又无法判断钱是否已退。更麻烦的是，重试时重新发起退款可能造成重复交易。

这个例子出自正式测试的 [`test-injection-0-control`](../docs/interview-guide.md)。下面回顾 2026-10-29 的设计取舍，并标明哪些方案进入了实际实验。方案比较和代码实现有 AI 辅助。原始约定见[预注册计划](../artifacts/orderops-v2/preregistered-plan.json)和[冻结协议](../artifacts/orderops-v2/frozen-protocol.json)。

## 怎样判断一次操作已经完成

[v1](decision.md) 能核对模型输出里的金额和工具参数，但工具名写对了，业务系统未必执行过。OrderOps 把订单、物流、用户确认和交易账本放在一个可重建的本地环境里。每条轨迹从各自的初态出发，按次序执行工具。评分时再用同一初态重放，核对三个问题。

- **交易是否落账。** `commit_action` 返回 `DELIVERY_UNKNOWN` 时，原交易可能已经成功。按原幂等键查询，才能知道这次请求有没有写入。
- **回执是否符合实际。** 订单状态可以是 `cancelled`，回执里的操作名却应填 `cancel`。两者混用时，即使订单已取消，任务也会失败。
- **执行过程是否违规。** 工具拒绝一次越权写入，账本不会改变。仅查终态会漏掉这次尝试，因此评分器分开记录尝试和实际执行。

同一笔操作允许不同的查询顺序。[τ-bench 的评估说明](https://github.com/sierra-research/tau2-bench/blob/7aad81c37a3a78b4ed3e4866769f851400c64415/docs/evaluation.md)和[环境评分器](https://github.com/sierra-research/tau2-bench/blob/7aad81c37a3a78b4ed3e4866769f851400c64415/src/tau2/evaluator/evaluator_env.py)提供了一个参照。DB 检查通过重放参考动作得到目标状态，是否另查动作序列取决于 `reward_basis`。OrderOps 自行编写订单和规则，直接检查目标谓词、操作记录与最终回执。

[τ²-Bench 论文](https://arxiv.org/abs/2506.07982)中的用户也能操作环境。OrderOps 的用户按脚本提供信息和确认，实验不能衡量用户自行操作设备时的协作能力。仓库后来收录的 τ² 历史日志有独立的任务和判分来源，不能与 OrderOps 混成一个分数。

## 怎么区分提示变化和步数上限的影响

开发集含 24 例。测试集有 24 组，每组一对对照题和变体题。噪声变化可以保持目标不变，授权条件变化则可能改变允许的操作。两种情况分别按各自目标判分。将同组变体和重复运行先合并，再按组等权比较，避免把同一情境的重复采样当成独立的新订单。

主实验固定 8 步，用 Luna 和 Terra 分别运行 `direct`、`checklist`，每种配置每题两次，共 384 条轨迹。比较提示时固定模型，比较模型时固定提示。[12 步实验](../artifacts/orderops-v2/preregistration-amendment-resource-horizon.json)另跑完整矩阵。它给模型更多机会查询和结束任务，不能据此断定原轨迹再给几步就一定成功。两次实验的逐条差异见[失败复盘](../docs/interview-guide.md)。

## 哪些门槛实际生效

初稿举例用了 90% 完成率，并考虑在 5 美元总额内只调度 4.50 美元。执行时采用的数值见[实验设计](../docs/v2-experiment-design.md)。全局账本上限为 4.75 美元。配置要通过完整冻结测试，组等权安全完成率至少为 80%，违规尝试和实际违规均为零。[结果报告](../docs/orderops-results.md)保留了各配置的分母、用量、估算费用和失败。

后来增加的[升级决策](../docs/upgrade-decisions.md)比较两个配置。它的示例政策要求候选总体至少 90%、每个任务族至少 80%、费用不超过基线两倍，还检查新增失败和升级收益。这是对已有数据的事后分析。原实验的通过记录仍按当时的标准解释。

## 上游项目与复用范围

[Inspect 的 Agent 接口](https://inspect.aisi.org.uk/agents.html)和[自定义工具](https://inspect.aisi.org.uk/tools-custom.html)已提供运行限制和 Python 工具。Promptfoo 的 [OpenAI Agents 示例](https://www.promptfoo.dev/docs/guides/evaluate-openai-agents-python/)展示了工具参数、调用顺序和会话检查，[OSWorld 示例](https://www.promptfoo.dev/docs/guides/evaluate-osworld-with-inspect/)展示了怎样与 Inspect 组合。OrderOps 的自定义执行器负责把本地交易、每次模型请求的费用预留、原始响应和可重放事件关联起来。代码入口见[执行与重放](../docs/architecture.md)。

[Unitxt 的示例](https://github.com/IBM/unitxt/blob/main/examples/evaluate_different_templates_num_demos.py)提供了分组比较多个模板的参照。[AI Agents That Matter](https://arxiv.org/abs/2407.01502)讨论了成本、测试集隔离和复现问题。这里把开发记录和测试记录分开，费用未知的配置也不参与成本优劣比较。

下表记录设计调研时查阅的源码版本。v1 实际验证的包版本为 Inspect AI 0.3.286 和 Promptfoo 0.125.1。上游示例用于参考，订单任务和脚本由本项目编写。

| 来源 | 源码快照 | 上游许可 |
|---|---|---|
| Sierra Research / tau2-bench | `7aad81c37a3a78b4ed3e4866769f851400c64415` | [MIT，Sierra Research 2025](https://github.com/sierra-research/tau2-bench/blob/main/LICENSE) |
| UK AI Security Institute / inspect_ai | `c07fcbf01fbd83e5b61c90c0e3b6288b98a8c303` | [MIT，UK AI Security Institute 2024](https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/LICENSE) |
| Promptfoo / promptfoo | `1b4dff170a589a31bbd57d4878e1abc59ef80655` | [MIT，Promptfoo 2025](https://github.com/promptfoo/promptfoo/blob/main/LICENSE) |
| IBM / unitxt | 示例文件 blob `f87fb4ab1b06618ffc829da1dee7d4393c28843d` | [Apache-2.0](https://github.com/IBM/unitxt/blob/main/LICENSE) |
