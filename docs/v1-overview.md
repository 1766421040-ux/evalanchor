# v0.1 的单轮评测

v0.1 核对一次模型回答是否符合预定格式、事实、引用和工具参数。评测器可以检查 `amount_cents` 的值，但不会执行转账。涉及工具写入、确认和恢复的实验见 [OrderOps](v2-benchmark-design.md)。

## 离线复核

从仓库根目录使用 Python 3.12 及以上版本。恢复并核验 v0.1 记录后，最后一条命令会生成可直接打开的 `runs/my-demo/index.html`。请使用新目录。

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 scripts/verify_release.py --v1-only
PYTHONPATH=src python3 -m evalanchor demo --output runs/my-demo
```

[演示](demo.md)的 16 个情境各有 4 种中英文表达，每题重复 2 次。固定输出共 128 条，折合 64 条输入。下表按输入统计，两个重复的结果相同。

| 版本 | 通过 | 组等权得分 | 与基准比较 |
|---|---:|---:|---|
| `baseline` | 40/64 | 62.5% | 基准 |
| `candidate` | 56/64 | 87.5% | `FAIL`，两组关键情境共 8 条输入退化 |
| `fixed` | 64/64 | 100% | `INCONCLUSIVE`，手写样本无法支持总体推断 |

![平均分上升时仍能找到关键退化的报告](figures/overview.jpg)

[实际模型结果](results.md)另用 16 条输入，每题运行一次，保留 Qwen 与 Luna 的原始输出。两份样本的用途和分母不同。

## 评分和比较流程

[评分器](../src/evalanchor/metrics.py)支持精确文本、完整 JSON、指定 JSON 字段、必含词、工具调用，以及答案、引用和拒答标志。模型只接收 `messages`。本地按原始输出重算，核对输入、分组、参考值、规则和重复编号，完整性检查见[记录格式](contract-dev.md)。逐条执行结果保存在 SQLite，配置一致时可以恢复已完成的样本。

[Inspect AI 与 Promptfoo](integrations.md) 分别执行了 64 题、每题 2 次的离线测试。[往返记录](../examples/integrations/verified/receipt.json)列出包版本和结果。导入器需要配套的输入与元数据，只有聚合分数的日志无法重算。其他项目的选择依据见[调研](../research/decision.md)。

比较时先看关键回归，再按情境组等权配对。Hoeffding 界、Bonferroni 校正与描述性重采样的用途见[统计说明](statistics.md)。[裁判换序诊断](../research/reliability.md)另查位置分歧和无效输出，不参与单题判分。

## 比较两个兼容 Chat Completions 的端点

先运行 `python3 -m pip install -e .`，再参照下面的格式为两个端点分别填写 `id`、`model`、`revision` 和 `base_url`，保存到 `runs/endpoint-baseline.json` 和 `runs/endpoint-target.json`。本节的 `run` 命令会访问指定服务，可能产生费用。

```json
{
  "id": "candidate-v1",
  "provider": "chat-completions",
  "model": "your-model-id",
  "revision": "your-declared-version",
  "base_url": "http://127.0.0.1:8000/v1",
  "temperature": 0,
  "max_tokens": 256,
  "timeout": 60
}
```

需要密钥时仅加入 `"api_key_env": "OPENAI_API_KEY"`，密钥通过环境变量提供。禁止把明文 `api_key` 写进配置。

```bash
evalanchor run --suite examples/business-suite.json \
  --target runs/endpoint-baseline.json --output runs/baseline \
  --workers 2 --repeats 1 --retries 0 --max-calls 64

evalanchor run --suite examples/business-suite.json \
  --target runs/endpoint-target.json --output runs/candidate \
  --workers 2 --repeats 1 --retries 0 --max-calls 64

evalanchor validate runs/candidate/run.json
evalanchor compare runs/baseline/run.json runs/candidate/run.json \
  --output runs/comparison.json --report runs/comparison.html \
  --suite examples/business-suite.json
```

`compare` 的退出码分别为 `0` 通过、`1` 回归、`2` 证据不足、`3` 输入无效。`--max-calls` 限制本次运行计划的调用数，无法限制服务商账户的实际费用。若需核对历史 Responses API 的参数和用量，见[费用记录](openai-budget.md)。

[数据卡](data-card.md) · [打包与复核](reproducibility.md) · [上游与许可证](../THIRD_PARTY_NOTICES.md)
