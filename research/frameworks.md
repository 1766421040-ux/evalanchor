# v1 如何选择运行框架

v1 要检验同一批输入在不同执行器下能否逐条对应。Inspect AI 提供 Python 任务与原生日志，Promptfoo 通过配置指定输入、提供者与断言。两套入口不同，正好用来检查导出、执行、导入后是否还保留了同一份输入和答案。实测包版本与记录数见[往返记录](../examples/integrations/verified/receipt.json)。

## 调研快照

下表记录 2026-10-29 查阅的源码，提交号只标识当时的版本。

| 项目 | 许可证 | 调研时的默认分支提交 | 核心价值 | 本项目的取舍 |
|---|---|---|---|---|
| [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness) | MIT | `d6de81643928d653435c431bae19945d41d32520`，2026-09-14 | 标准学术能力基准、模型后端和任务扩展，完整逐样本日志 | 未接入。导入时还需任务版本和答案抽取规则 |
| [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) | MIT | `19a11770f1557246402df69cb7cac253f4036848`，2026-10-29 | Task/Solver/Scorer、模型提供者、多轮工具任务、完整日志 | 使用公共接口导出任务，导入原生日志 |
| [LightEval](https://github.com/huggingface/lighteval) | MIT | `6d0cfb7d993471ba5a84e659f6263e1337c7c562`，2026-10-29 | 大量任务、后端与 sample-level 结果 | 已有 Inspect 后端，未另加运行依赖 |
| [OpenCompass](https://github.com/open-compass/opencompass) | Apache-2.0 | `0aa60698c0426971737d3b97989be9b808cb7896`，2026-10-28 | 中文生态、配置注册、任务划分、推理和汇总 | 参考后处理次序与多批次汇总方式 |
| [HELM](https://github.com/stanford-crfm/helm) | Apache-2.0 | `63754d05db6f874e41a395880fb573890a13e791`，2026-06-05 | 场景、适配器、指标分离，多维度透明测评 | 参考场景与数据分层，未引入运行时 |

上游许可见 [lm-eval](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/LICENSE.md)、[Inspect](https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/LICENSE)、[LightEval](https://github.com/huggingface/lighteval/blob/main/LICENSE)、[OpenCompass](https://github.com/open-compass/opencompass/blob/main/LICENSE)、[HELM](https://github.com/stanford-crfm/helm/blob/main/LICENSE)。数据集、模型和商标应另查各自的许可条件。

## 哪些信息能随日志保留下来

**Inspect AI** 的 [Sample](https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/src/inspect_ai/dataset/_dataset.py) 区分输入、目标、ID 和元数据。[Scorer](https://github.com/UKGovernmentBEIS/inspect_ai/blob/main/src/inspect_ai/scorer/_scorer.py) 可以从任务状态和目标生成评分。EvalAnchor 导出的任务只把 `messages` 发给模型，参考值留给本地评分器。[日志](https://inspect.aisi.org.uk/eval-logs.html)可保存逐样本记录与评分历史，导入时还会按[本地规则](../docs/contract-dev.md)重算一次。导入外部日志时，日志中的路径不能用来决定执行哪个评分脚本。

**lm-eval** 的 [Python API](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/python-api.md) 返回任务版本、few-shot 设置、指标方向和样本结果。[实验跟踪器](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/lm_eval/loggers/evaluation_tracker.py)记录系统提示和对话模板的哈希。[插件](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/plugins.md)可定义过滤器和指标。同一批生成结果经不同过滤器提取，准确率也会变。仅凭任务名和准确率无法核对两个版本。

**OpenCompass** 将推理、后处理和评分拆开，接口见[扩展说明](https://github.com/open-compass/opencompass/blob/main/docs/en/extension/extension_overview.md)和[注册表](https://github.com/open-compass/opencompass/blob/main/opencompass/registry.py)。[Evaluator 指南](https://github.com/open-compass/opencompass/blob/main/docs/en/extension/new_evaluator_and_summarizer.md)记录了一个容易漏掉的条件。汇总多次运行时，各批应返回完整、非空的 `details`，否则结果可能只代表最后一批。这也是 v1 在比较之前检查每条输入和重复编号的原因。

## 哪些依赖可以省去

[LightEval](https://github.com/huggingface/lighteval/blob/main/README.md) 已能用 Inspect AI 执行，且[任务配置](https://github.com/huggingface/lighteval/blob/main/src/lighteval/tasks/lighteval_task.py)保留数据版本、示例划分和生成参数。v1 直接使用 Inspect 的任务入口，省去另一套安装和版本校验。[HELM](https://github.com/stanford-crfm/helm/blob/main/src/helm/benchmark/scenarios/scenario.py) 的场景定义把输入和参考答案分开，便于核对数据划分。按当时的[维护政策](https://github.com/stanford-crfm/helm/blob/main/docs/maintenance_mode.md)，框架自 2026-06-01 转入维护模式，因此未选作运行依赖。

[Unitxt](https://github.com/IBM/unitxt) 的[模板分组](https://github.com/IBM/unitxt/blob/main/examples/evaluate_different_templates_num_demos.py)和[扰动示例](https://github.com/IBM/unitxt/blob/main/examples/robustness_testing_for_vision_text_models.py)提供了另一种组织数据的方式（[Apache-2.0](https://github.com/IBM/unitxt/blob/main/LICENSE)）。v1 把同一情境的措辞变化归到同一组，每组等权。[Evalchemy](https://github.com/mlfoundations/evalchemy) 组合多种任务，[AgentCompass](https://github.com/open-compass/AgentCompass) 则把模型、基准、执行器和环境分开。这两个项目只查阅了 README，未运行其基准。

[应用评测的字段差异](application-evals.md) · [本地复现](../docs/integrations.md) · [多轮工具实验](v2-goal-review.md)
