# 运行 OrderOps

从项目根目录开始。只看已发布的实验，用 Python 3.12 或 3.13 的标准库就够了。

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 scripts/verify_release.py
PYTHONPATH=src python3 -m evalanchor arena oracle --output runs/oracle-check.json
PYTHONPATH=src python3 -m evalanchor arena compare-horizons \
  experiments/test-v2/experiment.json experiments/test-long-v2/experiment.json \
  --output runs/my-horizon-comparison.json
```

恢复器根据[清单](../evidence/manifest.json)核对分片和原件。`oracle` 用参考策略检查 72 个任务能否完成，`compare-horizons` 按案例、配置、重复编号对齐两次实验。比较 8 步与 12 步时，两次实验分别请求了模型。要在同一组历史输出上比较结束条件，请看[写入后的最后一步](orderops-closeout.md)。

## 安装和测试

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python scripts/restore_evidence.py
python -m pytest -q
```

安装需要下载依赖。测试会在本机临时目录中建库，并在回环地址启动工作台。历史框架往返另见[集成步骤](integrations.md)。发布包的恢复和复核见[打包说明](reproducibility.md)。

## 规划一轮自己的实验

安装后先试下面的命令。它只列出计划，不读取密钥，不发请求。`4.75` 是以美元为单位的示例上限。

```bash
evalanchor arena run --split dev --output runs/my-development \
  --ledger runs/my-campaign.sqlite3 --campaign-id my-orderops --budget 4.75
```

要执行付费实验，先核对[配置](../examples/orderops/configs.json)中的模型和费率是否适合自己的账户。可用环境变量 `OPENAI_API_KEY` 或本地 `.env.local` 存放密钥。若本地还没有配置文件，可运行 `test -e .env.local || cp .env.example .env.local` 后编辑副本。加上 `--execute` 才会请求模型。不要用发布记录所在的目录做输出。

同一轮实验一直使用相同的 `--campaign-id` 和 `--ledger`。发出请求前，程序先预留这次调用的费用。拿到用量后按记录结算。收费未知时保留预留额，重启或换目录也不会释放。只有费率和用量上界成立时，这个本地限制才有效。需要核对实际账单时，以服务商记录为准。

有了自己的账本后，可以离线导出流水。

```bash
evalanchor arena budget --ledger runs/my-campaign.sqlite3 \
  --output runs/my-campaign-budget.json
```

仓库没有分发历史 SQLite 文件。要看过去的费用，恢复证据后读取 `artifacts/orderops-v2/campaign-budget.json`。[原始实验协议](v2-experiment-design.md)记录了模型版本、任务顺序、样本划分、计费假设和重试规则。
