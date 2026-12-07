# 端到端示例：4 客户 2 车的次日配送分配

**一条命令跑通 8 道门**，用来在 5 分钟内判断这个 skill 值不值得用：

```bash
python examples/e2e/run_demo.py          # 临时目录跑，跑完即删
python examples/e2e/run_demo.py --keep   # 保留研究目录，路径会打印出来
```

需要 `numpy` + `scipy`（求解器）。`check_solution.py` 与 `trace_matrix.py` 纯标准库。

## 它真跑什么

每一步都是真命令、核对退出码，任何一步失败整个脚本就失败——所以「跑通了」是真的跑通了。

| 步 | 命令 | 产出 |
|---|---|---|
| 0 | `env_check.py` | 环境缺什么 |
| 1 | `study.py init` | 研究目录 + 8 份骨架 |
| 2 | 覆盖 `docs/*.md` | 8 份已填好的阶段文档 |
| 3 | `study.py pass 0..7` | 逐道过门（Stage 3 显式 `--accept-synthetic`） |
| 4 | `study.py audit --strict` | 33 条断言 + 门记录，应全绿 |
| 5 | `milp_lab compare` | 强弱 formulation 的 LP 界对比 |
| 6 | `milp_lab solve` | 最优解 |
| 7 | `check_solution` | 独立校验器重算（不调求解器） |
| 8 | `trace_matrix` | 死变量 / 无出处约束 |
| 9 | `sensitivity --refine 10` | 三个参数扫描 + 翻转点二分细化 |

## 这个例子讲了什么

**问题**：4 个客户、2 辆车，每车最多 8 单，每启用一辆车固定成本 20，最小化「里程 + 固定成本」。

| 结论 | 数字 | 怎么来的 |
|---|---|---|
| 最优分配 | c0→车1、c1→车0、c2→车0、c3→车1 | MILP 证最优 |
| 最优值 | 85 | 求解器、全枚举、独立校验器三方一致 |
| 强形式 LP 界更高 | 75.3125 vs 73.7500 | `milp_lab compare` 实测 |
| 车 1 容量 < 6 单不可行 | 总容量 13 < 需求 14 | 敏感性扫描，保留为断口 |
| 固定成本不改变解结构 | 目标值随 F 线性变化 | 两车都必须启用 |

## 三件值得注意的事

1. **算例是合成的**，所以 Stage 3 必须显式 `--accept-synthetic`，并认下三条限制：
   结论只写算法相对表现、敏感性用假设区间、交付物带「数据为合成」字样。
   示例的 Stage 7 文首就写了这句话，全文没有任何「节省 x%」。
2. **n = 1 不报统计量**。Stage 6 的六个数（均值 / 中位 / 更好 / 更差 / 并列 / p 值）全部写「不适用」，
   而不是省略或硬凑一个 p 值。
3. **追溯矩阵是真的机器核对**。`trace_matrix.py` 查出 10 个变量、14 条约束全部有业务依据，
   并明确声明「这只证明结构上都有出处，不证明公式写对了」。

## 目录

```
examples/e2e/
├─ run_demo.py          一键跑通（核对每步退出码）
├─ docs/                8 份已填好的阶段文档（数字全部来自实跑）
├─ data/orders.csv      示例数据（合成，教学用）
├─ model_weak.json      弱 formulation（聚合容量，6 条约束）
├─ model_strong.json    强 formulation（逐变量打开，14 条约束）
├─ solution.json        milp_lab 导出的最优解
├─ rules.csv            约束 → 业务依据（trace_matrix 用）
├─ results/             参考产物：画像 / 追溯矩阵 / 敏感性 CSV（随仓库分发，证明示例真跑过）
└─ figures/             参考产物：敏感性 SVG 曲线（`run_demo.py` 会把新产物写进研究目录，不覆盖这里）
```

## 改它试试

改 `model_strong.json` 里 `cap_0` 的 `y0` 系数（当前 `-8`，即容量 8 单），
改成 `-6` 再跑 `run_demo.py`——Stage 6 的敏感性会告诉你哪个容量开始不可行。
这就是这个 skill 想让你做的事：**改一个参数，看到结论在哪失效。**
