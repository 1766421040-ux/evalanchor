# EvalAnchor

[English](README.en.md) · [![核验证据与软件](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml/badge.svg)](https://github.com/1766421040-ux/evalanchor/actions/workflows/verify.yml)

**在线演示**　[调换两轮评测](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor.html) · [核对 14 元退款](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor-closeout.html) · [全部 24 种顺序](https://1766421040-ux.github.io/1766421040-ux/#pairing) · [全部项目](https://1766421040-ux.github.io/1766421040-ux/#projects)

EvalAnchor 用已有的工具调用记录复核客服 Agent 的表现。换一个模型，原先能完成的任务丢了哪些？退款已经入账，为什么整条任务仍判失败？可以从两组配置的总分查到具体一轮，再对照工具回执、客服答复和评分条件。

[离线配对页](https://raw.githubusercontent.com/1766421040-ux/evalanchor/main/docs/repeat-pairing.html)收录了九组历史对照。保存为 `repeat-pairing.html` 后可直接用浏览器打开。

![零售任务的配对复核页。按原编号退化 49 次，交换候选第 3、4 列后变为 52 次](docs/preview.png)

## 换配置后多通过 21 次，原来能做的题丢了多少？

在 [τ²-bench 历史记录](docs/reliability.md)的 114 道零售题上，每道题各运行 4 次。GPT-4.1 配置通过 338/456 次，Claude 3.7 Sonnet 配置通过 359/456 次。按任务和重复编号逐一对照，**70 次从失败变为成功，49 次从成功变为失败**。这 49 次退化涉及 31 道题。

先看任务 33 和 49。两题都从四次全过变成四次全失，怎样重排都无法消除这 8 次退化。再点“交换第 3、4 列”，选择任务 80。两组配置在这题上原来都是“过、过、失、过”。交换后，多出一次改善和一次退化，两边的通过数都没变。

| 如何配对 | 这批记录中最少和最多的退化次数 |
|---|---:|
| 依照原始编号 | 49 |
| 所有题共用一个未知的列顺序 | 46 到 56 |
| 每道题可各自换序 | 39 到 61 |

原文件逐列记录了相同的模拟种子，因此报告原配的 **49 次**。后两行模拟丢失编号对应关系的情形。程序把每两列产生的退化数写入矩阵，通过线性指派求出全局上下界，再给出达到两端的排列。端点之间有些整数无法达到。[推导与逐条例子](docs/repeat-pairing.md) · [求解与证书](src/evalanchor/pairing.py) · [独立枚举](scripts/verify_pairing.py)

### 从源码复算

在 macOS 或 Linux 上使用 Python 3.12 或 3.13。克隆后，下面的历史复核只需标准库，无需模型密钥。导出文件请用尚未占用的路径。

```bash
git clone https://github.com/1766421040-ux/evalanchor.git
cd evalanchor
python3 scripts/verify_pairing.py
```

最后一条命令核对九组公开比较。下面的命令将零售案例的原文件下标和配对证据写入 `runs/retail.json`。

```bash
PYTHONPATH=src python3 -m evalanchor pairing archive \
  artifacts/reliability-v0.4/retail.json \
  --baseline gpt-4.1-2025-04-14 --candidate claude-3-7-sonnet-20250219 \
  --match recorded --cap 50 --output runs/retail.json
```

50 次是事后选取的示例上限。原配未超上限，退出码为 0。把 `recorded` 改成 `global`，并换一个输出文件名，可看到交换两列后总数变为 52，判定随配对改变，退出码为 2。这个命令只检查一项上限。完整的升级判断还要考虑成本、违规和任务类别。

## 在 OrderOps 里重放一次失败

OrderOps 是一个模拟订单环境。它从初始状态按顺序执行记录里的操作，核对交易、引用的凭证和结束动作。随仓保存了开发与测试阶段共 896 条模型轨迹。先恢复记录，再生成交互回放。

```bash
python3 scripts/restore_evidence.py
PYTHONPATH=src python3 -m evalanchor arena closeout \
  experiments/test-v2/experiment.json experiments/test-long-v2/experiment.json \
  --html runs/closeout.html
```

打开[退款时间线](https://1766421040-ux.github.io/1766421040-ux/replay/evalanchor-closeout.html)或刚生成的 `runs/closeout.html`。一笔 14 元的模拟退款在第 6 步提交，工具没返回确定回执。第 7 步按原幂等键查到交易，第 8 步又查了一次订单。钱已入账，但没有剩余步骤调用 `finish`。选“写入后再查订单”，再打开“允许额外一次本地 finish”，可看到这个条件如何改变结果。

| 8 步实验中的结束方式 | 通过次数 | 工具调用合计 |
|---|---:|---:|
| 原始运行 | 340 / 384 | 2,045 |
| 回读订单后结束 | 343 / 384 | 2,044 |
| 回读后允许额外一次本地结束 | 373 / 384 | 2,074 |
| 拿到回执后直接结束 | 373 / 384 | 1,980 |

最后两种方式都多通过 33 次。保留回读时有 30 条轨迹要多用一个结束动作。直接凭回执结束会跳过部分复查，若还有其他事项待办，过早结束也会丢分。独立运行的 12 步实验中，程序接手只多通过 1 次。这是对已知轨迹的事后回放，原分和已发生的模型费用保持不变。

[下载离线回放](docs/orderops-closeout.html?raw=1) · [时间线截图](docs/figures/orderops-closeout.png) · [判定代码](src/evalanchor/closeout.py) · [完整对照](docs/orderops-closeout.md) · [过早结束的反例](tests/test_closeout.py)

### 按升级规则比较

```bash
PYTHONPATH=src python3 -m evalanchor arena assess \
  experiments/test-v2/experiment.json \
  --baseline luna-direct --candidate terra-direct \
  --output runs/upgrade.json --markdown runs/upgrade.md
```

候选在 96 次中多完成 3 次，估算费用约为原来的 8.55 倍，超过[默认规则](docs/upgrade-decisions.md)的 2 倍上限。命令写出报告后以状态码 1 退出。要核对具体请求、工具结果或费用，运行 `PYTHONPATH=src python3 -m evalanchor arena serve --workspace experiments --port 8780`，打开[本地工作台](http://127.0.0.1:8780)。人工复核意见另存到本地数据库。

## 评分通过，客服报的金额也对吗？

```bash
python3 scripts/verify_v4.py --html runs/repeat.html
PYTHONPATH=src python3 -m evalanchor.refund_review --demo
```

打开 `runs/repeat.html`，在航空客服中点“查看 6 条金额差异”。两条满分记录里，工具都退了 414 美元，答复却分别写成 61 和 207 美元。这项规则只覆盖 600 条航空记录中的 64 条。若每题一遇失败就停，九份日志可略读 1,275/3,336 条，834 个“四次是否全过”的结论都保留了，恰好也漏掉这两条满分错额。

第二条命令比较“两单合计退 30 美元”和“两单各退 30 美元”。[逐笔核对](examples/refund_audit/links/README.md)保留答复支持的金额及原文位置，再按订单与回执比对。六份后续模拟日志中，逐笔调换不同金额有 284 种可能。即使使用文字参考，也有 67 种调换看不出来。[补查哪些订单](examples/refund_audit/links/visibility.md)解释了依据缺失时总额正确为何仍不够。

[扫描自己的航空日志](examples/refund_audit/scan.md) · [换一批文件复核](examples/refund_audit/transfer/README.md) · [订单与读数](examples/refund_audit/batch/README.md) · [判分协议](examples/refund_audit/links/protocol.md)

## 最多问三次检修情况，能确定排程是否按期吗？

每次只能问一台机器在指定时段内有没有停机。如果一张工序表能适用于所有剩余检修日历，就可以提前提交。若每种日历下都来不及，就确认改期。其余情况继续问，次数耗尽则保留待查。

在 16 份公开车间数据构造的 912 条模拟路径中，固定相同的范围查询接口，每次尽量平分候选日历能判定 673 条。依据交期和剩余次数选问题能判定 830 条，其中 384 条可以提交，446 条必须改期。逐条比对，新增 162 条，也失去 5 条。这些路径复用了车间数据。

[交互选题](examples/jobshop/questions/demo.html?raw=1) · [计算方法与退步案例](examples/jobshop/questions/README.md) · [提交时日历又变了](examples/jobshop/README.md) · [读取停机通知](examples/jobshop/notices/transfer/README.md)

## 运行与复核

恢复证据后，`python3 scripts/verify_release.py` 核对历史评分、升级判断和[全部 21 组配对比较](artifacts/repeat-pairing/summary.json)。这些结果描述固定的模拟任务和配置。重新请求模型或使用真实客户数据需要另行设计实验。

- [安装、测试和新实验](docs/running.md) · [恢复与打包](docs/reproducibility.md) · [代码结构](docs/architecture.md) · [更新记录](CHANGELOG.md)
- [OrderOps 数据卡](docs/orderops-data-card.md) · [冻结协议](docs/v2-experiment-design.md) · [原始成绩与费用](docs/orderops-results.md) · [故障排查](docs/interview-guide.md)
- [Inspect 与 Promptfoo 的兼容性测试](docs/integrations.md) · [旧版静态评测](docs/v1-overview.md) · [MIT 许可](LICENSE) · [上游数据与许可](THIRD_PARTY_NOTICES.md)
