# 恢复实验记录、离线复核和打包

所有命令在 macOS / Linux、Python 3.12+ 环境中从项目根目录运行。实验审核不需要 API 密钥、模型权重、SQLite 账本或 `calls/` 缓存；完整请求、响应和工具执行结果已在 `experiment.json` 内。

Python 3.12 改变了浮点求和实现；较早版本重放已保存的轨迹总费用可能出现末位差异。安装、复核与 CI 统一使用 Python 3.12 或更高版本。

## 从 Git 仓库到可复核实验

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 scripts/verify_release.py
PYTHONPATH=src python3 -m evalanchor arena serve --workspace experiments --port 8780
```

恢复器是 macOS/Linux 的标准库程序。只接受清单中的 `experiments/<id>/experiment.json`、`budget-receipt.json`、最终 campaign 预算、指定的 v2 HTML 报告，以及源码中逐项列出的五份大日志或报告，不接受任意目标路径。它核验传输分块、完整压缩流及原始文件的 SHA256/大小，限制单文件及总大小，再原子创建目的文件。遇到缺块、符号链接、目录穿越或内容不同的已存在文件时停止；不会替你删除、覆盖或修复证据。内容相同的文件直接核验后跳过。

原始大 JSON/HTML 的恢复路径和哈希见 [公开证据清单](../evidence/manifest.json)；这些明文路径在 Git 中忽略，因此使用恢复后的本地文件，不把它们当作 GitHub 网页链接。额外五份文件是 v1 演示 HTML、Inspect 指定原生日志、Promptfoo 原始结果，以及 v2 的 `horizon-comparison.json` 和 `results-summary.json`。路径白名单见 [`restore_evidence.py`](../scripts/restore_evidence.py) 的 `PUBLIC_TRANSPORT_FILES`，不匹配同目录其他任意文件。

`python scripts/restore_evidence.py --verify-only` 只检查已经恢复的明文文件，不创建或修改任何文件。SHA256 是清单一致性检查，不构成签名或生成过程真实性证明。

### 从已有副本升级

公开的 Promptfoo 日志去掉了本机目录 `config.basePath`。128 条输入、回答、分数和用量均未改变。[集成收据](../examples/integrations/verified/receipt.json)的 `frameworks.promptfoo.published_copy` 保留了旧日志和旧导入记录的 SHA-256。

如果恢复器提示 `Existing evidence differs`，先核对 `examples/integrations/verified/promptfoo/results.json`。只有当它的 SHA-256 与收据中的 `original_native_log_sha256` 相同时，才将这份旧日志移到仓库外备份，再运行 `python3 scripts/restore_evidence.py`。若摘要不同，保留现有文件并另用干净副本核查。

## 发布核验

1. `scripts/verify_release.py --v1-only` 保留历史框架日志哈希、严格输出重评分、两组演示对比、Qwen/Luna 静态结果核验。这个选项不表示整个发布通过。
2. `scripts/verify_v2.py` 默认要求全部发布实验。每个实验先独立重放工具与业务状态，再调用分析器重新评分和汇总，逐字段核对内嵌 `analysis` 与独立 `analysis.json`。主测试与资源敏感性测试还必须匹配冻结的任务、配置、提示、执行器和协议。
3. 同一脚本从公开 `budget-receipt.json` 重建每个请求的状态链和整数纳美元总额，核对每一步请求/响应摘要、响应 ID、结算费用及整个 campaign 的历史前缀。计费未知和孤立的收费尝试继续保留，不能悄悄按零费用处理。

```bash
# 开发期间只核对一个现成实验。输出明确标为子集，release_verified=false。
python scripts/verify_v2.py --experiment pilot-v2

# 最终发布核验；缺少任何必需证据即失败。
python scripts/verify_release.py
```

预算使用逐请求向上取整的整数纳美元。其总和可能略大于把原始浮点估价直接求和的值；核验按每笔结算金额逐一检查，不能把正常舍入差异当作漏账，也不能用大容差掩盖真实差额。费用是公开费率下的用量估算，未核验服务商账单。

完整的 `verify_release.py` 还会复核后续的升级判断和重复评测。

- `scripts/verify_v3.py` 重新计算四组升级判断，逐项核对公开的 JSON、Markdown、政策和证据指纹。被评估的原始轨迹仍来自 v0.2。
- `scripts/verify_v4.py` 默认使用随仓库发布的精简记录，离线复算[重复试验](reliability.md)。
- `scripts/verify_pairing.py --with-orderops` 直接枚举原记录的配对顺序，核对 21 组比较、上下界和[配对敏感性演示](repeat-pairing.md)。省略 `--with-orderops` 可在恢复前核对 9 组公开记录。若已备齐[清单](../artifacts/reliability-v0.4/sources.json)中的 9 份原始文件，可再加 `--raw-dir "$TAU2_RAW"` 核对每列模拟种子并重建派生表。

恢复记录后，第一条和第三条命令会同时核对 OrderOps 原始轨迹。若只想查看公开记录的重复试验报告，用第二条命令指定一个新文件即可。

```bash
python3 scripts/verify_v4.py --with-orderops
python3 scripts/verify_v4.py --html runs/repeat.html
python3 scripts/verify_pairing.py --with-orderops
```

## 维护压缩证据

原始文件先完成实验和分析核验，再建立压缩传输清单：

```bash
python scripts/build_evidence_bundle.py

# 如果单文件工作台也很大，可以一并压缩。
python scripts/build_evidence_bundle.py --report artifacts/orderops-v2/index.html
```

该脚本仅读取白名单公开证据。当前 manifest schema 2 将每个确定性 gzip 流切成最多 128 KiB 的块，再编码为 `evidence/parts/*.b64` ASCII 文件，每个文件最多 174,764 字节，便于受限上传接口传输。每块记录存储字节数/hash、解码字节数/hash；清单另外记录完整 gzip 和原始文件的字节数/hash，并严格绑定分块顺序、数量和字节总和。恢复先严格校验规范 base64，再核验完整压缩流，最后流式解压并核验原始文件。schema 1 的单个 gzip 对象仍可读取。

新增结果后应重新生成清单；不要手工改清单以掩盖结果变化。base64 只改变传输方式，原始日志、费用、分析和评分不变。明文实验及完整预算流水通过分块进入 Git，`analysis.json`、冻结协议等小文件可直接浏览；冗余调用缓存和数据库不进入发布包。旧的 `evidence/objects/` 被 Git 忽略，新发布只引用当前清单列出的 `parts/`，不上传残留旧对象。

## wheel、源码包与完整交付 ZIP

```bash
python -m pip install -e '.[test,build]'
python scripts/restore_evidence.py
python -m pytest -q
python scripts/verify_release.py
python -m build
python scripts/package_release.py
```

wheel 安装运行库、命令行入口和 [HTML 模板](../src/evalanchor/templates)。源码发行包、wheel 与完整 ZIP 共用文件发布策略 `release_policy.py`；用虚构密钥文件进行实际构建测试，并拒绝被跟随的源码符号链接。文件名过滤无法发现藏在普通源码字符串内的密钥，发布前仍需检查具体改动。源码发行包和完整 ZIP 包含文档、测试及公开明文证据；完整 ZIP 另提供 `RELEASE_MANIFEST.json` 的逐文件校验清单。源码 ZIP 不递归已有 `dist/`，也不包括嵌套 ZIP、压缩传输副本、`calls/`、SQLite、虚拟环境、模型权重或密钥。已有同名 ZIP 不会被覆盖。

构建版本号取自 [`pyproject.toml`](../pyproject.toml) 的 `project.version`。在 `dist/` 下按后缀区分安装包 `.whl`、源码发行包 `.tar.gz` 和完整交付包 `.zip`。后两者解压后从 `evalanchor-<版本号>/` 根目录复核。历史证据清单里的 `release_version` 保留生成证据时的版本。

完整 ZIP 已包含明文证据和恢复清单，因此恢复命令可以直接检查已存在的正确文件，不需要重复保存 gzip 或 base64 分块。源代码归档中的命令仍以归档根目录为起点。

CI 会先恢复证据，再进行单元测试与离线复核；构建工作在新的安装环境检查 wheel 和完整 ZIP 的可用性。离线核验和测试不发送模型请求。Inspect / Promptfoo 集成 CI 只运行本地合成 provider，结果不能当作模型表现。复现框架夹具所需的依赖下载属于安装步骤，与模型调用分开。

若要重新做真正的模型实验，请使用新目录、明确预算和共享账本；那是新实验，不是本节的离线复核。API 模型别名与服务端行为可能变化，不能保证新调用逐字复现历史生成。
