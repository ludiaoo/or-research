# 编排规程（可选模块）

> 本文件规定「谁做什么、怎么交接、什么算失败」。**不重复业务方法**——建模/求解/统计/写作的口径全在
> `../SKILL.md` 与 `../references/`。角色文件只写「读什么、写什么、不许做什么」。

---

## 0. 一句话

单上下文里，写模型的人和验模型的人是同一个，两者会一起错、一起绿。这个模块存在的唯一理由：
**让「这个解可行」「这个下界合法」这两句判定，来自一个没有参与建模的人。**

所以这里的价值是**隔离**，不是分工。分工用文档分节就能做，不需要多派一次 agent。

---

## 1. 角色与阶段映射

| 阶段 | 派给谁 | 产出 |
|---|---|---|
| 0 | 编排者自己做（分诊与数据契约是对话，不是交付） | `00_问题界定.md` |
| 1–2 | `modeler` | `01_可行解.md`、`02_模型卡.md` |
| 3–5 | `solver` | `03_算例与基线.md`、`04_精确解与下界.md`、`05_算法设计.md` |
| 6–7 | `reporter` | `06_计算实验.md`、`07_交付与结论.md` |
| **每个门** | `auditor`（额外一份） | `results/agents/sN_auditor.json` |

`auditor` 每个阶段都要派，包括它自己刚看过的阶段——上一门的审查不覆盖这一门。

---

## 2. 编排者只做四件事

| 职责 | 做法 | 硬禁止 |
|---|---|---|
| 分诊 | E1–E4、M1–M3，问完写进 `00` | 不许替用户选路线 |
| 派发 | `orchestrate.py dispatch` 出票据，按票据把文件路径交给角色 | 不许写自由文本（工具层面已封死） |
| 收件 | `orchestrate.py receipt` 校验通过后，按 `ok` 决定过门或退回 | 不许替 agent 补结论、不许把散文转述成数字 |
| 留痕 | `study.py pass/reopen` + `invalidate` | 不许绕过 `audit` 与审查回执 |

编排者**不建模、不解题、不算数**。它一旦开始写公式或算目标值，隔离就破了：下一份审查会读到它。

---

## 3. 三条旁路（不派 agent）

| 路线 | 为什么 |
|---|---|
| `M1 = 求解器直用` | 诉求是「快点解出来」，派 4 个 agent 的启动成本大于收益 |
| `amap/` 出图 | 只画已定稿的解，不产生判断，没有可审查的对象 |
| 单次问答（不建研究目录） | 没有阶段文档，也就没有交接契约 |

旁路时本模块完全不介入：不读 `agents/`、不产生 `results/agents/`、行为与 R2 逐字节一致。

---

## 4. 一次派发的完整流程

```bash
# 1) 编排者生成票据（只含文件路径，无自由文本）
python scripts/orchestrate.py dispatch --study <目录> --stage 2 --role auditor
#    → 打印票据 JSON（stage/role/allow/forbid）并记一次派发

# 2) 编排者按 agent 角色文件派发；agent 只读 allow 里的路径，把回执写到临时文件
#    （编排者自己记一个一次性串 canary，例如 ZXQ-7731-ONLY，只放在自己上下文里）

# 3) 收件：校验 schema / 隔离 / 只读 / 一致性，通过才落盘
python scripts/orchestrate.py receipt --study <目录> --stage 2 --role auditor \
    --file /tmp/receipt.json --canary ZXQ-7731-ONLY \
    --expect-hash "02_模型卡.md=<派发前的 sha256>"
```

**每个门最多派 2 次**：第 1 次产出、第 2 次按 `missing` 补齐。第 3 次由工具直接拒绝——
反复派发等于在用算力掩盖「工件没做出来」这个事实。

`reopen` 之后必须立刻：

```bash
python scripts/orchestrate.py invalidate --study <目录> --from 2
```

否则下游回执会假装还有效。

---

## 5. 回执契约

`results/agents/s<阶段>_<角色>.json`：

```json
{"stage": 2, "role": "auditor", "ok": false,
 "artifacts": ["02_模型卡.md", "results/audit_s2.txt"],
 "missing": ["§6 未给两套 formulation 的 LP 界对比"],
 "counterexample": {"kind": "constraint", "detail": "3 号车容量 8 时 C2 无解"},
 "next": "退回 Stage 2 补 LP 对比"}
```

| 字段 | 必填 | 判定方式 |
|---|---|---|
| `stage` | ✅ | 与 `--stage` 一致，否则拒收 |
| `role` | ✅ | 与 `--role` 一致 |
| `ok` | ✅ | 布尔；`true` 时 `missing` 必须为空 |
| `artifacts` | ✅ | 非空，且每个路径在磁盘上真实存在 |
| `missing` | ✅ | `ok=false` 时非空，且每条指到节号 |
| `counterexample` | 可空 | 给了反例但 `missing` 为空 → 判不一致 |
| `next` | ✅ | 只能以「过门 / 退回 / 等用户」开头 |

`auditor` 另需 `evidence.audit_exit`（`0` 或 `4`）——证明它真的跑了 `audit --strict`，
而不是凭阅读印象签字。

---

## 6. 回执什么时候失效

| 情形 | 判定 |
|---|---|
| 回执比被审文档旧 | 失效（文档改过了，审的是旧版） |
| `invalidate --from N` 之后、N 及以后的回执 | 失效 |
| `state.json` 里该门被 `reopen` | 由上面两条自动覆盖 |

失效的回执不能用来过门。`status` 会把它们标成 `⛔ stale`。

---

## 7. 隔离怎么被证明

| 机制 | 怎么验 |
|---|---|
| 无自由文本通道 | `dispatch` 不接受 `--note`，票据只由文件名生成 |
| canary | receipt 收件时扫描回执正文与全部 `artifacts`，命中即拒收 |
| 只读 | `--expect-hash` 比对派发前后的文档哈希，变了就拒收 |
| 不提问 | `missing` / `next` 里出现「请确认 / 是否需要 / 要不要 / 您希望」即拒收 |
| 真在判断 | 编排者**必须**在派发前埋一个错（如把 `LB` 改成 999.9），审查必须报出来 |

canary 证明「信息没漏」，埋错证明「判断有效」。两条都要过——只过 canary，可能只是个干净但无能的审查者。

---

## 8. 失败处置

| 情形 | 编排者做什么 | 不许做什么 |
|---|---|---|
| 回执 `ok=false` | 停在门，按 `missing` 退回上游阶段 | 不许宣布过门 |
| 回执被判不合格 | 按拒收原因重派（剩余次数内） | 不许手工改回执让它通过 |
| 两次都不合格 | 停，向用户报告缺什么 | 不许第 3 次派发 |
| agent 不可用 | 降级为单上下文自审，并在交付里标注「本轮无独立审查」 | 不许假装审过 |

---

## 9. 开关与成本

`orchestration.with_agents` 默认 `false`；`--with-agents` 显式开启。
一次完整研究多 4–6 次派发；实测若超过单 agent 的 2.5 倍耗时，需在交付报告里披露。
