# 可靠性检查中的分母

在 [v1 的一个回归测试](../tests/test_judge.py)里，裁判收到 2 道题，每题换序评判两次。第一题的两次选择都符合参考答案。第二题一次输出无法解析，一次没有输出。保留的两个有效判断全部正确，但四次调用中只有两次拿到了符合参考的判断。

| 字段 | 同一组记录的结果 | 分母 |
|---|---:|---|
| `verdict_coverage` | 2/4 | 全部判断 |
| `gold_agreement` | 2/2 | 有有效参考且可解析的判断 |
| `gold_agreement_all` | 2/4 | 有有效参考的全部判断 |

[判分程序](../src/evalanchor/judge.py)还会把换序后的选择还原到原答案身份。若裁判总选左侧，换序前后选择的实际答案就不同。这个诊断可以发现位置敏感，判定答案对错仍需独立参考。用下面的命令可重跑示例，无需调用裁判模型。

```bash
PYTHONPATH=src python3 -m pytest -q tests/test_judge.py::test_invalid_judgments_stay_in_denominators
```

## 调研快照

2026-10-29 查阅了以下项目。日期对应当时默认分支的提交。示例与外部数据的许可需分别核对，未对这些项目运行付费模型评测。

| 仓库 | 许可证与维护快照 | 已核实能力 | 对 EvalAnchor 的影响 |
| --- | --- | --- | --- |
| [AlpacaEval](https://github.com/tatsu-lab/alpaca_eval) | 代码 Apache-2.0，README 的数据标识为 CC BY-NC 4.0，main `cd543a1`，2025-08-09 | 成对偏好、随机换序、缓存、判分器分析、长度控制胜率 | 按原答案身份还原换序判断，单独核对数据许可 |
| [FastChat / MT-bench](https://github.com/lm-sys/FastChat/tree/main/fastchat/llm_judge) | Apache-2.0，main `587d5cf`，2025-06-02 | 单答案打分、成对判断、双向换序、不一致结果状态 | 保留两次判断，标注不一致 |
| [garak](https://github.com/NVIDIA/garak) | Apache-2.0，main `4b7761c`，2026-10-27 | probe/generator/detector/harness 插件与 JSONL 尝试记录 | 同一提示的多次生成归在同一组 |
| [Evidently](https://github.com/evidentlyai/evidently) | Apache-2.0，main `34771fe`，2026-09-10 | Report、Test Suite、CI/CD 检查、JSON/HTML、本地监控 UI | 把结果展示和发布判定分开 |
| [Giskard OSS](https://github.com/Giskard-AI/giskard-oss) | Apache-2.0，main `9a30fc3`，2026-10-29 | v3 Scenario/Check/Suite、不可变 Trace、多轮 Agent、质量与漏洞扫描 | 检查未运行和跳过项的处理 |
| [Inspect Evals](https://github.com/UKGovernmentBEIS/inspect_evals) | MIT，main `d1adf47`，2026-10-29 | Inspect 任务库、eval-set、日志，Inspect scorer 已支持聚类标准误和整簇 bootstrap | 以情境组为重采样单位 |
| [promptstats](https://github.com/paperwave/promptstats) | 仅查阅 main README，未引入代码，未独立核验许可 | 按输入配对比较、Holm、多种区间、两层 bootstrap、方差分解、实验性 mixed-effects | 区分统计估计和输入完整性检查 |

## 上游记录怎么解释

[FastChat](https://github.com/lm-sys/FastChat/blob/587d5cfa1609a43d192cedb8441cac3c17db105d/fastchat/llm_judge/common.py) 的 `play_a_match_pair` 会交换答案顺序，并保留两份原始判断。[AlpacaEval](https://github.com/tatsu-lab/alpaca_eval/blob/cd543a149df89434d8a54582c0151c0b945c3d20/src/alpaca_eval/metrics/helpers.py) 计算胜率时会筛掉不属于偏好值的输出。上表同时保留有效判断和全部判断两个分母，便于检查解析失败造成的影响。

[garak](https://github.com/NVIDIA/garak/blob/4b7761c2108446043012549cbe8f7c942cabb26d/garak/attempt.py) 在一个 `Attempt` 里保存一个源提示和多条生成结果。[Giskard](https://github.com/Giskard-AI/giskard-oss/blob/9a30fc3b8f78532fb74e2ef0f541fdc12b50e8e6/libs/giskard-checks/README.md) 在没有有效评估时返回 `pass_rate=None`，场景内检查失败后，剩余步骤可能跳过。这两个例子说明，生成条数、执行过的步骤和独立任务数需要分开记录。v1 未提供这两个框架的导入器。

[Inspect scorer](https://inspect.aisi.org.uk/reference/inspect_ai.scorer.html) 支持按组计算标准误与重采样区间。[promptstats](https://github.com/paperwave/promptstats/blob/main/README.md) 支持多次运行分析，`from_dataframe(..., repair=True)` 还能修复部分输入。v1 在比较前先查完整性，遇到重复或缺失直接拒绝。对有效记录，组 bootstrap 区间只描述已有观测。当所有组间差值恰好相同时，重采样区间宽度为零，仍不能由此推断总体没有风险。正式统计判断的前提见[统计说明](../docs/statistics.md)。

另见[重复试验](../docs/reliability.md)。其中按任务计算多次都成功的比例，和本页讨论的裁判换序一致性使用不同分母。
