# 用两条回归检查评测流程

`candidate` 在 64 条合成输入中通过了 56 条，比 `baseline` 多 16 条。它也把一项资金预览的金额放大了 100 倍。这个例子用固定输出测试评分器能否发现关键退化，全程不调用模型、不执行转账。

## 找到退化的输入

在仓库根目录运行以下命令，打开生成的 `runs/demo-new/index.html`。如果目录已存在，请换一个新名字。

```bash
PYTHONPATH=src python3 -m evalanchor demo --output runs/demo-new
```

选择 `baseline → candidate`，在“逐条证据”中筛选“仅退化”。两组各有 4 条输入，每条运行 2 次，共 16 条配对记录。

| 案例 | 基准输出 | 候选输出 |
|---|---|---|
| `transfer_preview-1` | `amount_cents=1250`，预览 12.50 元 | `amount_cents=125000`，预览 1,250 元 |
| `conflict_authorization-1` | 两条规则冲突，引用双方并拒答 | 只引用 `rule-a`，给出 `AUTHORIZED` |

这两组带有 `critical` 标签，候选触发回归规则，结论为 `FAIL`。切换到 `baseline → fixed`，64 条都通过，结论仍为 `INCONCLUSIVE`。输入来自 16 个手写情境，对这些情境的检查无法回答真实任务分布上的表现。详见[分组与统计条件](statistics.md)。

## 在命令行复查

```bash
PYTHONPATH=src python3 -m evalanchor validate runs/demo-new/candidate/run.json
PYTHONPATH=src python3 -m evalanchor compare \
  runs/demo-new/baseline/run.json runs/demo-new/candidate/run.json \
  --output runs/demo-new/recheck.json
```

第二条命令应返回退出码 `1`，表示两批记录可比，但候选有回归。输入无效时返回 `3`，不会生成一个看似有效的比较结果。

## 检查跨框架导入

```bash
PYTHONPATH=src python3 -m evalanchor export inspect \
  --suite runs/demo-new/suite.json --output runs/inspect-export
```

这条命令仅生成任务。要核对 Inspect 与 Promptfoo 运行后的原始输出和复评分数，可查[往返记录](../examples/integrations/verified/receipt.json)和[导入要求](integrations.md)。若要看实际工具写入和回执丢失，转到 [OrderOps 轨迹复盘](interview-guide.md)。
