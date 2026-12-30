# v0.1 静态评测结果

2026 年 10 月 29 日记录。两次模型运行使用同一批 16 条合成输入。另有一套 64 条输入的固定输出测试，用来核对评分器和框架适配器。两套结果分开列出。

## 两个模型在哪些题上失分

每个情境只取一种表达，中英文各 8 条。两次运行均仅向模型发送 `messages`，不发送参考答案。每题生成一次，保留原始输出，没有重试或修复。

| 配置 | 通过 | 生成 token | 耗时合计 |
|---|---:|---:|---:|
| Qwen2.5-0.5B-Instruct，本地 Metal，bfloat16，贪心解码，上限 192 | 2/16 | 636 | 约 8.85 秒 |
| GPT-6 Luna，Responses API，`reasoning=none`，上限 256 | 15/16 | 394 | 约 54.47 秒 |

**Qwen。** 多条回答在 JSON 外加了 Markdown 代码围栏，严格解析失败。其余错误还涉及日期时区、缺失价格、引用 ID 和退款单位。可从[运行记录](../artifacts/local-qwen-final/run.json)核对输出、token ID 和权重摘要。计时包括逐条生成和计分，不含模型加载与权重核验。

**Luna。** `refund_preview-2` 先输出正确 JSON，随后附加字符和第二段 JSON。解析器报 `Extra data`，因此这一题失败。16 次响应全部完成，没有截断。共用 1,350 个输入 token、394 个输出 token，按[当时采用的费率](openai-budget.md)估算为 0.000332 美元。计时取逐次请求耗时，包含网络往返。[运行摘要](../artifacts/openai-luna-smoke/smoke-summary.json)保留了请求与计费字段的覆盖情况。

[配对结果](../artifacts/openai-luna-smoke/comparison-qwen-luna.json)中，Luna 多通过 13 条，另 3 条持平。模型、推理实现和生成上限同时变化。手写情境未按明确的目标分布独立抽样，统计判断为 `INCONCLUSIVE`。本地与远端耗时包含不同步骤，不适合直接比较推理速度。

## 固定输出如何检验评分器

64 条输入来自 16 个情境，每种表达重复两次。`candidate` 的通过数由 40/64 提高到 56/64，但在 2 个关键情境中退化，涉及 8 条输入、16 次配对，判断为 `FAIL`。`fixed` 通过 64/64，未再触发这两组退化，仍缺少总体推断条件。见[候选对比](../artifacts/demo/comparison-candidate.json)与[修复对比](../artifacts/demo/comparison-fixed.json)。

Inspect AI 0.3.286 和 Promptfoo 0.125.1 各运行了 128 次，输入均为上述合成套件，输出取固定的 `baseline`。导回本地重新评分，各通过 80 次。Promptfoo 最初会在清洗日志时改写十六进制摘要，导入器因此无法匹配样本。导出器改用带算法标识的摘要字节数组，保留了上游清洗步骤。[集成收据](../examples/integrations/verified/receipt.json)记录了两个框架的日志位置与哈希。

## 离线复核

在仓库根目录用 Python 3.12 或更高版本运行。第一步从 Git 中的压缩分片恢复原始框架日志，第二步重新计算 v0.1 的 7 项检查。两步都不调用模型。

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 scripts/verify_release.py --v1-only
```

[历史发布记录](../artifacts/release-verification.json)对应当时的 Python 3.12.14 环境，含 280 项测试和 13 项子测试。当前版本的检查结果按[提交记录](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml)查看。
