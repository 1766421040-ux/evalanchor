# 导入应用评测时，哪些字段会影响结论

同样一行“失败”，可能是模型答错、服务请求出错、评分器无法提取答案，或者上一步失败后根本没运行。这几种记录影响的分母不同。v1 实际接入了 [Promptfoo 和 Inspect](../docs/integrations.md)，下表保留 2026-10-29 调研的其他项目作对照。

| 项目 | 适合复用的能力 | 核验状态 | 选择判断 |
|---|---|---|---|
| [Promptfoo](https://github.com/promptfoo/promptfoo) | 配置驱动的模型/prompt/断言矩阵，Python provider、assertion、导出结果 | MIT，默认分支 `1b4dff170a589a31bbd57d4878e1abc59ef80655`（10-29），release 0.125.1（10-25） | 验证过配置导出与执行结果导入 |
| [DeepEval](https://github.com/confident-ai/deepeval) | 用例与指标协议，RAG、工具、轨迹指标，pytest 式工作流 | Apache-2.0，`90e230cbe916c73240a48312c494065a39bf52d1`（10-29） | 保留错误、费用和跳过项的字段可作参考 |
| [Ragas](https://github.com/vibrantlabsai/ragas) | RAG 样本协议、claim/NLI评分、上下文 ID | Apache-2.0，`298b68274234c060deacab3cf5fb52aa3a20e885`（02-24），release v0.4.3（01-13） | 语义指标另需模型和上下文 |
| [Phoenix](https://github.com/Arize-ai/phoenix) | OTel/OpenInference 轨迹、dataset/experiment、自托管服务 | 根目录及 phoenix-evals 为 ELv2，`9089efc2bdbd7d71286cd27a3b731b132f41fb79`（10-29） | 未引入服务端代码 |
| [TruLens](https://github.com/truera/trulens) | OTel 装饰器、span 选择器、Metric、Run API | MIT，`2437c3a3d4956a97520ffa94f839a94fda20eafe`（10-28），2.16.0（10-19） | 参考轨迹与人工标注的关联方式 |
| [旧版 τ-bench](https://github.com/sierra-research/tau-bench) | 交互式客户支持环境及历史轨迹 | MIT，README 标注任务已过时，转向 tau2-bench | 不使用旧任务作新实验的基准 |
| [τ-bench 2.0](https://github.com/sierra-research/tau2-bench) | 多语言/语音交互、冻结任务、分别记录任务得分和事后评审 | MIT，`7aad81c37a3a78b4ed3e4866769f851400c64415`（10-29），README 为 2.0 | 不同任务版本分别解释 |
| [BFCL](https://github.com/ShishirPatil/gorilla/tree/main/berkeley-function-call-leaderboard) | AST、执行/状态检验，生成与评分分离 | Apache-2.0，默认分支 `6ea57973c7a6097fd7c5915698c54c17c5b1b6c8`（03-23） | 区分工具参数的检查与实际执行 |

Ragas 当时已由 `explodinggradients/ragas` 迁到 `vibrantlabsai/ragas`。DeepEval 的 `setup-v0.1.0` 是另一项发布记录，不能据此确定库版本。表中提交按默认分支记录，BFCL 的全仓库推送时间包含其他分支活动。

## 运行和评分用的是哪份输出

Promptfoo 的 [Python provider](https://github.com/promptfoo/promptfoo/blob/main/site/docs/providers/python.md) 用 `call_api(prompt, options, context)` 返回结果，[Python assertion](https://github.com/promptfoo/promptfoo/blob/main/site/docs/configuration/expected-outputs/python.md) 用 `get_assert(output, context)` 检查输出。[ProviderResponse](https://github.com/promptfoo/promptfoo/blob/main/src/contracts/providers.ts) 还可包含 `raw`、`tokenUsage`、`latencyMs`、`cost` 和 `cached`。EvalAnchor 把输出绑定到输入指纹和重复编号，导入后按同一份规则复评。离线重放只能测出本地处理耗时，无法从中推算在线请求延迟。

[DeepEval 的用例](https://github.com/confident-ai/deepeval/blob/main/deepeval/test_case/llm_test_case.py)把输入、实际输出、期望值、检索上下文与工具调用分开。[指标接口](https://github.com/confident-ai/deepeval/blob/main/deepeval/metrics/base_metric.py)还保留错误、费用与 `skipped`。若忽略这些状态，两个实际覆盖范围不同的实验可能显示相同的均分。

## 引用匹配与语义判断

[Ragas 的样本](https://github.com/vibrantlabsai/ragas/blob/main/src/ragas/dataset_schema.py)保留检索上下文及其 ID。[Faithfulness](https://github.com/vibrantlabsai/ragas/blob/main/src/ragas/metrics/_faithfulness.py) 将回答拆成声明，再检查上下文能支持其中多少条。没有声明时返回 NaN，计算均分时要同时报告有多少回答可评分。

v1 的 [`grounded_answer`](../src/evalanchor/metrics.py) 只核对 `answer`、`citations` 和 `abstain`。例如规则发生冲突时，拒答并列出双方引用才符合预期。这个分数无法衡量一段自由文本中有多少陈述能从资料推出。

[TruLens](https://github.com/truera/trulens/blob/main/README.md) 展示了如何用 OTel 记录运行，再按轨迹选择评测输入。Phoenix 根目录的[许可证](https://github.com/Arize-ai/phoenix/blob/main/LICENSE)及 [phoenix-evals 许可证](https://github.com/Arize-ai/phoenix/blob/main/packages/phoenix-evals/LICENSE)在调研快照中均为 Elastic License 2.0。两个项目只作设计参考。

## 工具参数与实际执行

[BFCL](https://github.com/ShishirPatil/gorilla/blob/main/berkeley-function-call-leaderboard/README.md) 将生成与评分分开，工具调用可检查语法结构，也可检验执行后的状态。v1 检查工具名称和参数，后续 [OrderOps](v2-goal-review.md) 另行记录模拟账本与交易回执。

[τ-bench 2.0](https://github.com/sierra-research/tau2-bench/blob/7aad81c37a3a78b4ed3e4866769f851400c64415/README.md) 区分不同版本的任务输入、任务得分和事后评审。[旧仓库](https://github.com/sierra-research/tau-bench/blob/main/README.md)也标记了过时的任务。复核 [τ² 历史日志](../docs/reliability.md)时沿用其原始奖励和任务版本，跨版本的同名题不能直接配对。
