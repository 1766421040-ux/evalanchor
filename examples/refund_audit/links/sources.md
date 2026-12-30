# 航空退款复核的另六份记录

六份文件均为发布者提供的文字模拟。每份采用 50 道航空题，每题运行四次。这里只从完整记录中找能建立“查单、变更、回执、答复”关系的多订单片段。同一道题、同一个订单或同一笔金额会被不同代理反复遇到。

| 数据来源和许可 | 采用哪次运行 | 解释时要考虑什么 |
| --- | --- | --- |
| [CloudSurf-4B-FC，CloudSurf](https://huggingface.co/datasets/cloudsurf-software/tau2-trajectories-cloudsurf-4b-fc/blob/179f7f1d2c3fc400655a06b6db13fb7e1add41ca/README.md) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 取已更换用户模拟器配置的重跑版。默认 `llm_agent`，GPT-5.2 模拟用户，低推理强度。 | 使用该版本的 [SHA256SUMS](https://huggingface.co/datasets/cloudsurf-software/tau2-trajectories-cloudsurf-4b-fc/blob/179f7f1d2c3fc400655a06b6db13fb7e1add41ca/SHA256SUMS) 复核原件。不把被替换版本再计一次。 |
| [RapidChat，badr7](https://huggingface.co/datasets/badr7/rapidchat-data/blob/d2a8f7462f083f826fc95f83b77b4b7d06f923b9/README.md) · MIT | 只取 `eval/` 下带政策提示笔记与不带笔记两份结果。GPT-6.1-sol 模拟用户，文件内代理标识为 `openai/viperclaw`。 | 作者说明曾用 50 题中 30 道训练题的轨迹训练，设计笔记前也看过测试任务的失败样例。两份都不适合估计未见任务上的模型泛化。 |
| [SapientAI-Agent-Opus-5，Publicis Sapient](https://huggingface.co/datasets/lalitkumarps/sapientai-agent-opus-5-tau2-trajectories/blob/5ff74a44c1bed4c24a3bdfaf908bb8a665de6c4f/README.md) · MIT | Claude Opus 5，GPT-5 模拟用户。采用自建代理框架。 | 框架用 `send_message_to_user` 发送答复。复用原有协议，统计可以关联的片段，不能擅自把每次工具调用当成一条可见答复。 |
| [Qwen3.6-35B-A3B，Comvera](https://huggingface.co/datasets/debdootmiitd/tau3-bench-qwen3.6-35b-a3b-v0/blob/157415de88947ca2efec6ab16c6a6820fb6dc962/README.md) · [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0) | A 和 B 分别开启、关闭思考。取 `trajectories/` 和 `config_b_trajectories/` 的原始结果。日志标出 `gpt-4.1` 模拟用户，发布者在说明中将 A 的配置列作 GPT-4.1-2025-04-14。 | 两种设置共享模型和任务。忽略 `reviewed/` 中已有的事后诊断与评分。 |

来源按公开评测文件可用性抽取。原始日志留在本机，只保留经核验的来源、摘要与派生计数。按 Hugging Face 的固定提交记录原始字节数，并复核 LFS SHA-256 或原始 Git blob。为了同时保留多个同名文件，下载后在文件名前添加短名，文件内容不变。各模型使用的任务、代理、模拟器条件并不一致。比较金额复核方法时，应让每种方法读取同一批答复，不能把跨文件差异解释成某个模型更好。

## 按原规则能核对多少组

原规则要求同一客户在一条回复前有多笔不同订单的退款，每张订单能由查单记录及对应工具回执确认，且这段工具操作不能混有其他写入。六份新文件均通过消息结构检查。每份有 200 条运行记录，任务编号与试次组合互不重复。

| 代理设置 | 保留答复 | 涉及订单笔数 |
|---|---:|---:|
| CloudSurf-4B-FC | 6 | 17 |
| RapidChat，带政策笔记 | 6 | 24 |
| RapidChat，不带政策笔记 | 8 | 29 |
| SapientAI-Agent-Opus-5 | 12 | 36 |
| Qwen3.6，关闭思考 | 11 | 44 |
| Qwen3.6，开启思考 | 8 | 30 |
| 共计 | 51 | 180 |

239 段候选工具操作中排除了 188 段。按第一个排除原因计，121 段含其他写入，57 段重复操作同一订单，8 段付款记录不符合只追加一笔退款的要求，1 段缺少答复，1 段有工具错误。保留的 51 段各涉及 2 到 7 张订单。

把 1,200 段原始消息逐一比对，未发现与旧 19 份的重复或新文件内部重复。只保留消息角色、正文、工具名和参数再比对，也没有完全相同的记录。51 条关联答复全文都不同，但只涉及 6 个题号，编号都在旧记录中出现过。180 笔退款对应 24 个不同订单号，179 笔使用旧记录中出现过的订单号。这些材料适合检验抽取器遇到不同表述时的表现，覆盖新任务的证据很有限。
