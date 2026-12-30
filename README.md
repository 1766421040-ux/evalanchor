# EvalAnchor

[![Verify evidence and software](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml/badge.svg)](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml)

EvalAnchor 按顺序重放客服 Agent 的工具调用，可以核对退款何时入账、客服报了多少、评分器依据哪一步判分。你可以换个结束时点重新计分，原始轨迹和分数都会保留。

**一笔 14 元的模拟退款，钱已退，任务为什么失败？** 第 6 步提交后没收到确定回执。第 7 步按原幂等键查到交易，第 8 步又核对了一次订单。账本没错，但 8 次机会已经用完，Agent 没能调用 `finish` 告知客户结果。

[下载这笔退款的交互回放](docs/orderops-closeout.html?raw=1) · [查看判定代码](src/evalanchor/closeout.py) · [复算每种策略](docs/orderops-closeout.md)

![在订单时间线上切换结束时点与工具次数，查看哪些记录转为通过](docs/figures/orderops-closeout.png)

## 重放这笔退款

在 macOS 或 Linux 上用 Python 3.12 或 3.13 运行。克隆后以下步骤都可以离线完成，无需模型密钥。

```bash
git clone https://github.com/1766421040-ux/evalanchor.git
cd evalanchor
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 -m evalanchor arena closeout \
  experiments/test-v2/experiment.json experiments/test-long-v2/experiment.json \
  --html runs/closeout.html
```

打开 `runs/closeout.html`。先选“写入后再查订单”，再打开“允许额外一次本地 finish”。同一条记录从通过变为失败，又恢复通过。再次导出时请换一个文件名。

| 在哪一步交给程序结束 | 最多用几次工具 | 通过次数 | 工具调用合计 |
|---|---:|---:|---:|
| 原始运行 | 8 | 340 / 384 | 2,045 |
| 回读订单后 | 8 | 343 / 384 | 2,044 |
| 回读订单后 | 8，另允许一次本地结束 | 373 / 384 | 2,074 |
| 查到交易回执后 | 8 | 373 / 384 | 1,980 |

两种做法都多通过了 33 次。要保留写后复查，就得给其中 30 次多留一个结束动作。直接凭回执结束能省下部分查询，但会跳过复查。如果客户还要求提供另一份材料，过早结束反而会丢分，见[回归测试](tests/test_closeout.py)。

这里把同一批模型已经走过的步骤放回 OrderOps 订单环境，只用当时可见的工具结果判断程序能否接手。48 个案例由 4 个配置各跑 2 次，原始模型请求和费用不变。另一次允许 12 步的实验，程序接手只多通过 1 次。

## 原评分通过，金额也说对了吗？

在 [τ²-bench 的历史记录](docs/reliability.md)中，有两次任务拿了满分。工具各退了 414 美元，客服却分别写成 61 和 207 美元。打开下面生成的页面，选“查看 6 条金额差异”，可以核对消息位置和金额。规则只覆盖 600 条航空记录中的 64 条。

```bash
python3 scripts/verify_v4.py --html runs/repeat.html
PYTHONPATH=src python3 -m evalanchor.refund_review --demo
```

第二条命令把“两个订单合计退 30 美元”换成“各退 30 美元”，展示同一个数字能填在哪些位置。若把小计抄到每一笔上，即使数字都能在原话里找到，归属仍然错了。[逐笔核对](examples/refund_audit/links/README.md)提供新旧实验对照、英文样例和可复用的检查函数。

**答复读对了，还会漏查吗？** 把同一批里两笔不同金额调换，总额不会变。六份公开模拟日志中有 284 种调换，即使用文字参考逐笔核对，仍有 67 种完全看不见。可以[找出最少要补查的订单](examples/refund_audit/links/visibility.md)。

另一种漏检来自提前停止。每道题按重复编号依次检查，一遇失败就停止，3,336 次历史运行可以略过 1,275 次。834 个“四次是否全过”的结论都保留了，前面两条满分错额却都被跳过。这是用已有记录估算的取舍。

[扫描自己的航空日志](examples/refund_audit/scan.md) · [换一批文件复核](examples/refund_audit/transfer/README.md) · [订单号与读数](examples/refund_audit/batch/README.md)

## 换模型前，先看哪些题会退步

同样的 50 道航空题，每道跑 4 次。GPT-4.1 配置通过 112/200 次，o4-mini 配置通过 118/200 次。若要求同一道题 4 次全过，前者有 20 道，后者有 19 道。打开 `runs/repeat.html` 可以看到，换配置后有 7 道题新达标，也有 8 道不再达标。

要试自己的升级标准，用仓库自建的 OrderOps 实验。恢复证据后运行下面的命令。[示例政策](docs/upgrade-decisions.md)要求费用不超过两倍。候选多完成 3/96 次，费用却约为原来的 8.55 倍，所以命令会写出报告并以状态码 1 退出。

```bash
PYTHONPATH=src python3 -m evalanchor arena assess \
  experiments/test-v2/experiment.json \
  --baseline luna-direct --candidate terra-direct \
  --output runs/upgrade.json --markdown runs/upgrade.md
```

用 `PYTHONPATH=src python3 -m evalanchor arena serve --workspace experiments --port 8780` 启动[本地工作台](http://127.0.0.1:8780)。这里可以查看 896 条多轮轨迹的模型请求、工具回执、最终状态与账单估算。人工复核写入单独的本地数据库。

## 把同一问题放到排程里

每次只能问一台机器在指定时段内有没有停机，最多问三次。即使还剩三种可能的检修日历，只要能找到一张对三者都可行的工序表，就能交付。[逐步选问题](examples/jobshop/questions/demo.html?raw=1)可以看到每次回答排除了哪些日历。

在 16 份公开车间数据上模拟 912 条路径。两种策略都能查询一段时间。每次尽量平分候选日历，有 673 条路径能确定可以提交或必须改期。根据交期和剩余次数选问题，能确定的路径增加到 830 条，其中 384 条可以提交，446 条必须改期。逐条对照，新增了 162 条，也失去了 5 条。

[查看退步的例子与计算方法](examples/jobshop/questions/README.md) · [提交时日历又变了](examples/jobshop/README.md) · [读懂停机通知后再执行](examples/jobshop/notices/transfer/README.md)

## 运行与复核

- [安装、测试和新实验](docs/running.md) · [恢复与打包](docs/reproducibility.md) · [更新记录](CHANGELOG.md)
- [OrderOps 数据卡](docs/orderops-data-card.md) · [冻结协议](docs/v2-experiment-design.md) · [原始成绩与费用](docs/orderops-results.md) · [故障排查](docs/interview-guide.md)
- [Inspect 与 Promptfoo 的兼容性测试](docs/integrations.md) · [旧版静态评测](docs/v1-overview.md) · [上游数据与许可](THIRD_PARTY_NOTICES.md)
