# v0.1 的 16 次模型请求与费用

2026-10-29，`gpt-6-luna` 对 16 条手写输入各生成一次，15 条符合字段要求。服务返回的用量为 1350 个输入 token 和 394 个输出 token。按当日记录的价格估算，合计 0.000332 美元。逐条结果见[实验记录](results.md)，请求、响应和费用明细见[原始文件](../artifacts/openai-luna-smoke)。

## 只检查计划

在仓库根目录运行下列命令。默认模式先打印预算就退出，无需密钥，也不访问模型服务。

```bash
python3 scripts/run_openai_smoke.py
```

使用仓库中的默认配置，输出应包括 `mode=dry-run`、`planned_calls=16`、`max_output_tokens=256` 和 `conservative_estimate_usd=0.01187625`。这一项是预留估计。实际生成通常短于每题 256 个 token 的上限，因此预留和最终用量不同。

## 费用如何计算

[请求脚本](../scripts/run_openai_smoke.py)和[适配器](../src/evalanchor/openai_provider.py)使用当时的[价格表](https://developers.openai.com/api/docs/pricing)快照。单位均为每百万 token 的美元价格。重跑前应另查模型可用性和当期价格。

| 用途 | 历史单价 | 计数依据 |
|---|---:|---|
| 预留输入 | 0.25 | 每次按 UTF-8 字节数加 2048 个封装余量估算，采用当时较高的缓存写入费率 |
| 预留输出 | 0.50 | 每次按输出上限计算 |
| 本次已知普通输入 | 0.10 | 响应中报告的输入用量 |
| 本次已知输出 | 0.50 | 响应中报告的输出用量 |

脚本只接受预估不超过 0.05 美元的计划。这是本地检查，不能限制服务商账户的账单。若用量缺失、服务层级或模型标识变化，或无法确认缓存写入费用，适配器将 `cost_usd` 记为 `null`。复核 `known_cost_subtotal_usd` 时需同时查看 `unknown_cost_records`。失败的请求也可能产生费用。

## 复跑会产生新请求

历史请求使用 [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)，`reasoning.effort=none`、`service_tier=default`、`store=false`、`truncation=disabled`、`stream=false`，不启用工具。模型只接收题目消息。原生响应包含多个文本段时按原顺序合并，达到输出上限时保留未完成的响应。

下面的 `--execute` 会联网并可能计费。脚本优先从环境变量 `OPENAI_API_KEY` 读取密钥，也接受根目录 `.env.local` 中的单个字面值。不要把密钥写进示例配置、命令参数或版本库。每次执行使用新的输出目录。

```bash
python3 scripts/run_openai_smoke.py --execute --output runs/openai-luna-new
```

可选 `--repeats 2` 将计划调用数增加到 32，`--max-output-tokens 512` 提高每次输出上限。先去掉 `--execute` 查看新计划。脚本使用一个工作线程，不自动重试。发生 HTTP、传输或不支持的响应错误时，后续未执行的样本仍作为错误保留在分母中。

`run.json`、`suite.json`、SQLite 日志、`budget-plan.json` 和 `smoke-summary.json` 保存在输出目录。记录的 `response.model` 可用来追踪服务返回的标识，无法保证同一模型别名始终对应同一份权重。重复请求也不会增加独立业务情境数。
