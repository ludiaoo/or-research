# or-research

[![tests](https://github.com/ludiaoo/or-research/actions/workflows/ci.yml/badge.svg)](https://github.com/ludiaoo/or-research/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)

**把一个业务场景（或一篇论文）变成能执行、能解释、能复算的优化方案。**

它既是给 Agent 用的工作规程（`SKILL.md` + 22 篇 references），也是一组可独立运行的命令行工具——
分诊、建模、求解、验解、敏感性、统计、出图都在同一个仓库里，不预设问题领域或求解器。

当前版本 **v1.4.0** ｜ MIT ｜ **100 项离线测试** ｜ 克隆即可用，不需要 `pip install` 这个项目本身。

## 它解决什么问题

| 你的处境 | 它怎么处理 |
|---|---|
| 说「帮我优化一下配送」，但不知道该先要数据、先建模还是先选算法 | 入口分诊四种起点四条路径，再按阶段问 6 个决策点；不问完不建模 |
| 模型跑出来了，被问「凭什么信这个数」答不上来 | 强制要下界、gap、独立校验器；没有证书不许写「最优」，没有基线不许报提升 |
| 要复算一篇论文，又不想变成「改原文」 | 把原文当基准独立重算，差异写归因，不改原文数字 |
| 交付的方案只有一张图和目标值 | 执行清单落到「谁 / 何时 / 做什么」，结论分「确定 / 有条件 / 仅本算例」 |
| 数据是脏的，清洗完心里没底 | 清洗留痕（对象/判据/影响行数），保守/基线/激进三档都跑一遍才许说「稳健」 |

## 什么时候**别**用它

- **纯预测 / 分类 / 纯报表**：转交对应的 skill，它不训练模型。
- **只想要一段能跑的模型代码**：现成的代码生成类工具更快；本 skill 的价值在流程与证据，不在替你写代码。
- **已有专属规程的仓库**（例：TDDO 卡车—无人机项目）：转交项目级 skill，它会接管具体命令。
- **只想「解快点」**：走「求解器直用」路线（`M1=求解器直用`），别按论文标准做两周。

## 30 秒试一下

```bash
python scripts/env_check.py                 # 第 0 步：环境缺什么
python examples/e2e/run_demo.py             # 一条命令把 8 道门真跑一遍（约 30 秒）
```

第二条会依次跑完 `init` → 8 份阶段文档 → 逐道 `pass` → `audit` → 求解 → 独立校验 → 追溯矩阵 → 敏感性，
**每一步都核对退出码**，任何一步失败整个脚本就失败。跑通时输出「✅ 端到端跑通」。
示例是一个 4 客户 2 车的分配问题，结论是「最优 85，求解器 / 全枚举 / 独立校验器三方一致；
车 1 容量低于 6 单则不可行」。完整说明见 [`examples/e2e/README.md`](examples/e2e/README.md)。

想自己动手，从这里开始：

```bash
python scripts/study.py init demo --root . --idea "次日配送线路优化"
python scripts/study.py ask 0 --study ./demo                 # 先问，别先做
python scripts/study.py audit --study ./demo                 # 缺什么工件，逐条列出来
```

之后每道门都是三段：`ask N` 采集决策 → 按回答填 `0N_*.md` → `pass N` 留痕、`audit` 复核。
卡住时先跑 `status` 看在哪道门，再按 `SKILL.md` 顶部的「卡在哪，看哪篇」索引去翻参考文档。

## 它交付什么

- **八道阶段门**：入口分诊 → 需求与数据契约 → 建模 → 求解 → 解读 → 灵敏度 → 交付；
  `state.json` 是跨会话唯一进度依据，`reopen` 可回退，`audit` 逐阶段盘点工件是否真的存在
  （缺公式、缺下界、缺 gap 表会被点名，不是只看字数的空门禁）。
- **一条命令跑通的端到端示例**：`examples/e2e/run_demo.py`，8 道门 + 全部工件，30 秒见结果。
- **可检验的工件**：模型卡（含约束→业务依据的追溯矩阵）、具体可行解、独立校验器、LP 界、
  integrality gap、敏感性曲线。对应脚本：`check_solution.py`（纯标准库）、`sensitivity.py`
  （CSV + SVG + 翻转点，`--refine` 二分定位阈值）、`trace_matrix.py`（查死变量与无出处约束）。
- **求解器与算法**：MILP（HiGHS / 可选 Gurobi）+ ALNS / SA / TS / GA 四引擎（含故意写错的负对照自测）。
- **统计纪律**：强制同 `(算例, 种子)` 配对，A/B 独有行必须报，口径混用直接返回非零码。
- **结果可视化**：高德静态底图 + 可选 JS 层；方案切换、逐条/架次显隐、无人机架次、禁飞区。
- **可选的多 agent 编排**：让审查者拿到独立上下文，`ok=false` 时不许过门（默认关，见下文）。
- **参考文档 22 篇**：建模规范、算法手册、证明规程、实验统计、能力边界、无人机专题，
  另有 `工具手册.md`（脚本逐个用法）与 `硬红线.md`（35 条全文）。

## 安装

不是 Python 包，克隆到 Agent 的 skills 目录即可：

```bash
git clone https://github.com/ludiaoo/or-research.git or-research
# 目标位置：~/.workbuddy/skills/or-research/
```

环境要求 **Python 3.10+**。大多数脚本纯标准库，只有两个要真求解：

| 依赖 | 谁需要 | 必需性 |
|---|---|---|
| 标准库 | `env_check.py`、`study.py`、`data_profile.py`、`check_solution.py`、`expstats.py`、`paired_stats.py`、`orchestrate.py`、`algotemplates/`、`adapt_tddo.py`、`build_map.py` | 自带 |
| `numpy` + `scipy` | `milp_lab.py`（HiGHS 后端）、`sensitivity.py` | 用 MILP / 敏感性时 |
| `gurobipy` | `milp_lab.py` 可选优先后端；`solver_bench.py` **硬依赖**（需许可证） | 用求解器调优时 |
| `requests` | `amap/assets/amap_client.py`（POI、矩阵、路径、静态地图） | 用高德接口时 |

不确定缺什么？`python scripts/env_check.py` 会逐项列出来，缺必需项才返回非零。

## 快速开始

```bash
# 0. 环境自检：Python 版本、依赖、求解器许可、高德 key、编码
python scripts/env_check.py

# 1. 算法引擎自检（三项 + 一个故意写错的负对照；负对照抓不到错就说明测试本身失效）
python scripts/algotemplates/selftest.py

# 2. 建一个研究目录（8 个阶段文档 + state.json + data/ results/ figures/）
python scripts/study.py init demo --root . --idea "把这句换成你的业务设想"
python scripts/study.py status --study ./demo

# 3. 生成 MILP 样例，对比强弱 formulation 的 LP 界与 integrality gap
python scripts/milp_lab.py demo --out ./lab
python scripts/milp_lab.py compare ./lab/pmed_strong.json ./lab/pmed_weak.json

# 4. 算法演示：最近邻基线 vs ALNS / SA / TS / GA
python scripts/algotemplates/demo_tsp.py

# 5. 全量测试（84 项，离线、无需 Gurobi 与高德 key）
python -m unittest discover -s tests -v
```

第 3 步需要 `numpy + scipy`；第 5 步不需要。

## 命令速查

```bash
# 环境与阶段门
python scripts/env_check.py [--json]
python scripts/study.py init <name> --root <dir> --idea "<用户原话>"
python scripts/study.py ask <阶段号> --study <dir>
python scripts/study.py status --study <dir>
python scripts/study.py audit  --study <dir> [--strict] [--json]   # 盘点工件；--strict 才拦截（退 4）
python scripts/study.py pass <阶段号> --note "..." --decision "0.1=<选择>" --rationale "<思路>" --study <dir>
python scripts/study.py reopen <阶段号> --note "<为什么回退>" --study <dir>

# 数据与统计
python scripts/data_profile.py orders.csv --key order_id --time ts --out profile.md
python scripts/paired_stats.py A.csv B.csv --keys instance,seed --value objective --expect-n 160 --csv pairs.csv
python scripts/expstats.py --help        # gap 表 / 透视表 / 性能剖面

# 建模、求解、验解、敏感性
python scripts/milp_lab.py solve spec.json --solver auto --time-limit 60 --gap 0
python scripts/check_solution.py model.json sol.json --json          # 验解，不需要求解器
python scripts/sensitivity.py model.json --sweep "cons.cap_0.ub=10:60:7" \
    --refine 12 --out results/sens.csv --svg figures/sens.svg          # 扫描 + 二分定位翻转点
python scripts/trace_matrix.py model.json --rules rules.csv --out results/trace.csv
                                                                      # 追溯矩阵：死变量 / 无出处约束
python scripts/solver_bench.py spec.json --threads 1 --repeat 3 --out bench.csv

# 编排（可选）
python scripts/orchestrate.py dispatch --study <dir> --stage 4 --role auditor
python scripts/orchestrate.py status   --study <dir> [--strict]

# 出图与测试
python amap/scripts/build_map.py payload.json -o map.html --no-js
python -m unittest discover -s tests -v
```

`build_map.py` 其他常用参数：`--size 1024x1024`、`--scale 2`、`--pad 0.86`、`--shift-px -80`、`--cache-dir`。

## 目录结构

```
or-research/
├─ SKILL.md                  唯一入口：30 秒上手 / 分诊 / 六环节 / 八检查点 / 工具索引
├─ README.md                 本文件
├─ CHANGELOG.md              版本记录（含每轮改了什么、量化前后对比）
├─ LICENSE / NOTICE          MIT；第三方材料说明（高德数据条款、示例数据性质、依赖许可）
├─ docs/                     GitHub Pages 站点：演示页 index.html + 截图 preview.png
├─ agents/                   多 agent 编排（可选，默认关）
│  ├─ ORCHESTRATION.md       编排规程：四职责 / 三条旁路 / 回执契约 / 失效规则
│  └─ modeler|solver|auditor|reporter.md   四个角色契约（输入 / 输出 / 硬禁止）
├─ references/               22 篇（含工具手册.md 与 硬红线.md）
├─ examples/
│  ├─ e2e/                   端到端示例：run_demo.py 一条命令跑通 8 道门
│  └─ sample_*.json          高德出图样例：solution → payload
├─ tests/
│  ├─ test_repo.py           9 项仓库级（结构 / 示例 / 凭据 / 脚本帮助）
│  ├─ test_gates.py          15 项门禁（一句废话必须被拒、不许跨门、LB>z 判红、门记录为空判红）
│  ├─ test_tools.py          24 项工具（双实现对撞、容差边界、丢点检测、xlsx 显式报错）
│  ├─ test_orchestration.py  23 项编排（自由文本拒收、canary 正反、只读哈希、派发上限、失效）
│  ├─ test_regression.py     3 项零回归（输出与 golden 逐字节一致）
│  ├─ test_docs.py           10 项文档守卫（引用必须存在、首屏有入口、体积上限、版本一致）
│  ├─ golden/                零回归基线（8 份，归一化后逐字节比对）
│  └─ fixtures/              study_good（8 阶段达标）+ model_small 与 5 个解（对撞用）
├─ scripts/
│  ├─ env_check.py           环境自检（版本 / 依赖 / 许可 / key / 编码）
│  ├─ study.py               阶段门状态机 + audit 工件断言（33 条 + 门记录）
│  ├─ data_profile.py        CSV/TSV 客观画像（xlsx 等显式报错，不静默）
│  ├─ check_solution.py      通用独立校验器（纯标准库，不调求解器）
│  ├─ milp_lab.py            MILP 求解 / 松弛 / 强弱对比 / 解校验
│  ├─ sensitivity.py         单参数扫描 → CSV + SVG 曲线 + 翻转点（--refine 细化）
│  ├─ trace_matrix.py        变量↔约束↔目标↔业务依据（查死变量、无出处约束）
│  ├─ solver_bench.py        Gurobi 参数档案对比
│  ├─ expstats.py            gap 表 / 透视表 / 性能剖面
│  ├─ paired_stats.py        配对符号检验
│  ├─ orchestrate.py         编排执行层（票据 / 回执 / 失效）
│  └─ algotemplates/         base + ALNS / SA / TS / GA + selftest / demo
└─ amap/                     高德可视化模块
   ├─ MODULE.md              payload 全字段、key 类型、公式、五关校验
   ├─ assets/                amap_client.py / map_template.html / .env.example
   ├─ scripts/               adapt_tddo.py（solution → payload）/ build_map.py（payload → HTML）
   └─ references/pitfalls.md 七类地图坑，按症状查
```

## 高德可视化

模块只画**已定稿的解**：不求解、不算距离、不产生也不修改任何数字。进图前必须已过独立校验器且 `results/` 定稿；
图上数字与 CSV 不一致时，先查两套口径（矩阵累加 vs 路径几何，同点实测可差 4%），**不许让地图去凑报表**。

`examples/sample_payload.json` 是现成可用的 payload（4 客户 / 2 卡车 / 1 架次 / 1 禁飞区，合成数据）；
换自己的解时按 `amap/MODULE.md` 的字段契约准备，或用 `adapt_tddo.py` 从 `solution_set*.json` 转换。

```bash
# 用自己的 key 重新出图（需要 AMAP_KEY）
AMAP_ENV_FILE=/path/to/your/.env python amap/scripts/build_map.py \
  examples/sample_payload.json -o demo.html --size 1024x1024 --scale 2 --no-js

# solution → payload → 页面
python amap/scripts/adapt_tddo.py examples/sample_solution.json -o /tmp/payload.json
python amap/scripts/build_map.py examples/sample_payload.json -o /tmp/map.html --no-js
```

`--no-js` 不注入任何前端凭据，输出可提交的纯静态页面；不加该参数时从 `.env` 读 JS key，生成可拖拽版本。
页面自带：多方案切换、线路两级显隐、架次独立勾选、禁飞区按真实半径、静态底图 base64 内嵌（断网可开）。

## 在线演示

`examples/sample_payload.json` 渲染出的页面已部署为 GitHub Pages：
**https://ludiaoo.github.io/or-research/**

![演示页面](docs/preview.png)

## 多 agent 编排（可选，默认关）

单上下文里「建模的人」和「验模型的人」是同一个，两者会一起错、一起绿。要拿到**独立**判定，
必须让审查者看不到上游的推理——这件事文档改不掉，只能靠上下文隔离。

```bash
python scripts/orchestrate.py dispatch --study <dir> --stage 4 --role auditor   # 票据（只含文件路径）
python scripts/orchestrate.py receipt  --study <dir> --stage 4 --role auditor \
    --file receipt.json --canary <一次性串>                                        # 收件 + 四关校验
python scripts/orchestrate.py status   --study <dir> [--strict]                 # 各门回执是否可用
python scripts/orchestrate.py invalidate --study <dir> --from 2                 # reopen 后作废下游
```

它**不派 agent**——派发由 Agent 按 `agents/*.md` 执行；脚本管契约：票据无自由文本通道（`--note` 直接拒），
回执必须过 schema / canary / 只读哈希 / 问句 四关，每门最多派 2 次，失效回执不能用来过门。

- **什么时候开**：结论要经得起外部质疑（论文、对外交付、基准复算）。
- **什么时候不开**：`M1=求解器直用`、地图出图、单次问答——派 4 个 agent 的启动成本大于收益，旁路零痕迹。

## 配置

调高德接口时，复制 `amap/assets/.env.example` 为 `.env`：

```ini
AMAP_KEY=...          # Web 服务：距离矩阵 / POI / 静态地图 / 驾车路径
AMAP_JS_KEY=...       # JS API：注入页面，靠控制台域名白名单兜底
AMAP_JS_SECRET=...    # 与 JS key 配套的安全密钥（securityJsCode）
```

两类 key 权限不同，不能混用：`AMAP_KEY` 能扣配额，只在服务端使用，**绝不写进页面**；
JS key 必须公开在页面里，安全性靠域名白名单。没有 JS key 也能出完整图，只是不能拖拽。

`amap_client.py` 的查找顺序：用户主目录 → skill 根 → 当前目录向上 8 级 → `AMAP_ENV_FILE` 显式指定；
进程环境变量优先级最高。`.env` 不要提交（`.gitignore` 已忽略）。

## 设计原则

- **工件优先**：每个环节必须交付可检验工件（公式、可行解、校验器、gap、敏感性曲线），没有就不算过关。
- **路线先定**：求解器直用 / 自研算法 / 完整研究 / 业务方案四条路线判据不同，别把「只想解快点」按论文标准做。
- **数字唯一来源**：里程与费用照抄定稿 `results/`；口径冲突先查矩阵累加 vs 路径几何，不许让图去凑报表。
- **如实写边界**：每个「提升 x%」都要有分母、算例数与前提；超时、失败、负结果都进表。

## 已知边界

| 项 | 边界 |
|---|---|
| 分支定价 / 分支割 | 仅设计要点，无实现 |
| 证明 | 提供模板，不做机器验证 |
| CP-SAT / OR-Tools | 有建模对照表，但不在依赖内 |
| 遗传算法 | 完整实现，弱于 ALNS/TS 属方法特性，选型前看 `references/算法手册.md` |
| `audit` | 只做结构 + 数值 + 大小关系断言，不做语义正确性——数字自洽但建模错误的模型卡仍会通过 |
| `sensitivity.py` | 一次只扫一个参数；翻转点靠四类信号（结构指纹 / 斜率 3× 中位 / 状态切换 / 约束活跃集），`--refine N` 可二分定位阈值（N=12 精度约步长/4096）；仍不保证零漏报，报告会给分辨率 |
| `check_solution.py` | 只认 `milp_lab` 那种模型格式；自定义数据结构需先转 JSON |
| `data_profile.py` | 只读文本表格（CSV/TSV）；xlsx/json/parquet 显式报错，**不会**静默读成 0 行 |
| `solver_bench.py` | 依赖 Gurobi 许可证，默认固定 1 线程以保证时间可比 |
| `orchestrate.py` | 只约束「票据不发摘要」，无法阻止 agent 主动去读工作区其他文件；每门 2 次派发上限 |
| `trace_matrix.py` | 只判「结构上有没有出处」：死变量、只在目标里、无业务依据；判不了公式写得对不对 |
| `examples/e2e/` | 示例数据是**合成**的（4 客户 2 车），只用于打通流程；结论不外推，交付物带免责字样 |
| 高德出图 | 只画定稿解，不做实时导航或轨迹回放；需要自备 key |
| 零回归基线 | `tests/golden/` 在 Windows + Python 3.13 上生成，跨平台差异需 `REGRESSION_UPDATE=1` 重生成并记录 |

## 测试与 CI

`tests/` 共 **100 项**，全部离线，不需要 Gurobi 或高德 key：

| 文件 | 项数 | 守的是什么 |
|---|---|---|
| `test_repo.py` | 9 | 目录结构、示例转换、payload 契约、视野计算、凭据零明文、脚本 `--help` |
| `test_gates.py` | 18 | 门禁真能拦住空工件：一句废话过不了 Stage 2、不能跨门、`LB > z` 判红、决策表空/追溯矩阵缺失或漏行判红、解释性文字不被误计为约束 |
| `test_tools.py` | 33 | 校验器与求解器**双实现对撞**、容差正反配对、不可行点不许丢、xlsx 显式报错、翻转点二分定位、追溯矩阵三类问题 |
| `test_orchestration.py` | 23 | 票据拒收自由文本、canary 正反配对、只读哈希、问句拒收、派发上限、失效判定 |
| `test_regression.py` | 3 | 零回归：`init/ask/status/decisions/audit/check_solution` 输出与 golden 逐字节一致 |
| `test_docs.py` | 14 | 引用必须存在、资源索引覆盖、首屏有入口、体积上限、红线 35 条、三处版本号一致、description ≤1024 字符且保留关键触发词、**端到端示例真能跑通** |

有意改动输出时：`REGRESSION_UPDATE=1 python -m unittest tests.test_regression`，并在 `CHANGELOG.md` 记一笔。

`.github/workflows/ci.yml` 在 Python 3.10 与 3.13 上跑同一套测试，另加 `selftest.py` 与 `demo_tsp.py`。
`scripts/study.py audit --strict` 有阶段不达标时退出码 4，可直接接 CI。

## 更新日志

逐轮改动、量化前后对比、breaking 变更都在 [`CHANGELOG.md`](CHANGELOG.md)。

## 许可

MIT，见 `LICENSE`。高德返回的底图与坐标数据受其自身服务条款约束，本仓库不含任何凭据或下载的瓦片；
示例数据为合成数据——这些第三方说明单独放在 `NOTICE`，以免影响许可证识别。
