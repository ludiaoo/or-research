#!/usr/bin/env python3
"""追溯矩阵：变量 ↔ 约束 ↔ 目标 ↔ 业务依据。

它回答三个静态可判的问题（纯标准库，不求解）：

1. **死变量**：模型里声明了，但既不在目标、也不在任何约束里 → 白建一个变量，或漏了一条约束。
2. **只在目标里**：进了目标却没进约束 → 通常意味着约束漏了（成本会无限小）。
3. **无业务依据的约束**：约束名没在 `--rules` 里给出依据 → 写不出「谁在什么情况下不能用」，这约束多半是拍脑袋加的。

用法：
    python trace_matrix.py model.json                       # 打印可粘贴进模型卡 §9 的表格 + 问题清单
    python trace_matrix.py model.json --rules rules.csv     # 带上业务依据
    python trace_matrix.py model.json --check               # 只自检，有问题退出码 2
    python trace_matrix.py model.json --out results/trace.csv

rules.csv 格式（两列，表头可有可无）：
    constraint,rule
    cap_0,4 米车厢最多装 12 单
    assign_0,每个客户必须且只能收一次

退出码：0 无问题；2 有死变量 / 只在目标里 / 缺业务依据；3 输入错误。
不做的就是「语义对不对」——公式有没有真的表达那句业务规则，只能人看。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

EXIT_OK, EXIT_BAD, EXIT_INPUT = 0, 2, 3
INF = float("inf")


def fail(msg: str, code: int = EXIT_INPUT) -> "NoReturn":  # noqa: F821
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_spec(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        fail(f"找不到模型文件：{p}")
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        fail(f"{p} 不是合法 JSON（第 {e.lineno} 行）：{e.msg}")
    if not isinstance(spec.get("vars"), (dict, list)):
        fail("模型必须是 {\"vars\": {...}, \"cons\": [...]} 结构")
    return spec


def load_rules(path: str | None) -> dict[str, str]:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        fail(f"找不到 rules 文件：{p}")
    rules: dict[str, str] = {}
    with p.open(encoding="utf-8-sig", newline="") as fh:
        for i, row in enumerate(csv.reader(fh)):
            if not row or all(not c.strip() for c in row):
                continue
            if i == 0 and row[0].strip().lower() in ("constraint", "约束", "name"):
                continue
            if len(row) < 2:
                continue
            rules[row[0].strip()] = row[1].strip()
    return rules


def build(spec: dict) -> tuple[list[str], dict[str, dict], list[str]]:
    raw = spec["vars"]
    names = list(raw.keys()) if isinstance(raw, dict) else [v["name"] for v in raw]

    def obj_of(name: str) -> float:
        v = raw[name] if isinstance(raw, dict) else next(x for x in raw if x["name"] == name)
        return float(v.get("obj", 0.0) or 0.0)

    cons: dict[str, dict] = {}
    for k, c in enumerate(spec.get("cons") or []):
        nm = str(c.get("name") or f"c{k}")
        terms = {vn: float(co) for vn, co in (c.get("terms") or {}).items() if abs(float(co)) > 0}
        for vn in terms:
            if vn not in names:
                fail(f"约束 {nm} 引用了不存在的变量 {vn}")
        cons[nm] = {"terms": terms, "lb": float(c.get("lb", -INF)), "ub": float(c.get("ub", INF))}
    return names, cons, list(cons)


def analyze(names: list[str], cons: dict[str, dict], rules: dict[str, str],
            obj_of) -> tuple[list[dict], list[str], list[str], list[str]]:
    covered: dict[str, list[str]] = {n: [] for n in names}
    for cname, c in cons.items():
        for vn in c["terms"]:
            covered[vn].append(cname)

    rows, dead, obj_only, no_rule = [], [], [], []
    for vn in names:
        in_obj = abs(obj_of(vn)) > 0
        cs = covered[vn]
        if not cs and not in_obj:
            dead.append(vn)
            status = "死变量（目标与约束都没用到）"
        elif not cs and in_obj:
            obj_only.append(vn)
            status = "只在目标里（约束可能漏了）"
        else:
            status = "已覆盖"
        rows.append({"kind": "var", "name": vn, "in_obj": "是" if in_obj else "否",
                     "used_by": " ".join(cs), "status": status})

    for cname, c in cons.items():
        rule = rules.get(cname, "")
        if not rule:
            no_rule.append(cname)
        rows.append({"kind": "cons", "name": cname, "in_obj": "—",
                     "used_by": " ".join(sorted(c["terms"])),
                     "status": rule or "（待填：这条约束对应哪句业务规则）"})
    return rows, dead, obj_only, no_rule


def to_markdown(rows: list[dict], cons_order: list[str]) -> str:
    by_name = {r["name"]: r for r in rows if r["kind"] == "cons"}
    lines = ["| 约束 | 涉及变量 | 业务依据 |", "|---|---|---|"]
    for cname in cons_order:
        r = by_name[cname]
        lines.append(f"| {cname} | {r['used_by']} | {r['status']} |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="追溯矩阵：变量↔约束↔目标↔业务依据（静态检查，不求解）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='示例：python trace_matrix.py model.json --rules rules.csv --out results/trace.csv')
    ap.add_argument("model", help="模型 JSON（与 milp_lab.py 同格式）")
    ap.add_argument("--rules", default=None, help="约束→业务规则 CSV（constraint,rule）")
    ap.add_argument("--out", default=None, help="输出 CSV（kind,name,in_obj,used_by,status）")
    ap.add_argument("--check", action="store_true", help="只自检：有问题返回退出码 2")
    args = ap.parse_args()

    spec = load_spec(args.model)
    rules = load_rules(args.rules)
    raw = spec["vars"]
    obj_of = (lambda n: float(raw[n].get("obj", 0.0) or 0.0)) if isinstance(raw, dict) \
        else (lambda n: float(next(x for x in raw if x["name"] == n).get("obj", 0.0) or 0.0))

    names, cons, order = build(spec)
    rows, dead, obj_only, no_rule = analyze(names, cons, rules, obj_of)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["kind", "name", "in_obj", "used_by", "status"])
            w.writeheader()
            w.writerows(rows)

    if not args.check:
        print(f"# 追溯矩阵：{spec.get('name') or Path(args.model).stem}")
        print(f"# 变量 {len(names)}　约束 {len(cons)}　带业务依据 {len(cons) - len(no_rule)}\n")
        print(to_markdown(rows, order))
        print()

    problems = 0
    if dead:
        problems += len(dead)
        print(f"❌ 死变量 {len(dead)} 个（目标与约束都没用到）：{'、'.join(dead[:8])}")
        print("   要么删掉，要么它本该出现在某条约束里——那说明约束漏了。")
    if obj_only:
        problems += len(obj_only)
        print(f"❌ 只在目标里的变量 {len(obj_only)} 个：{'、'.join(obj_only[:8])}")
        print("   进了目标却没进约束，最小化时会被推到下界——通常意味着漏了一条约束。")
    if no_rule:
        problems += len(no_rule)
        print(f"❌ 没有业务依据的约束 {len(no_rule)} 条：{'、'.join(no_rule[:8])}")
        print("   写不出「谁在什么情况下不能用」，这约束多半是拍脑袋加的；"
              "补到 --rules 里，或从模型里删掉。")
    if not problems:
        print(f"✅ 全部覆盖：{len(names)} 个变量、{len(cons)} 条约束都有出处。")
        print("   注意：这只证明「结构上都有出处」，不证明公式写对了——那要看推导。")
    if args.out:
        print(f"CSV → {args.out}")
    return EXIT_BAD if problems else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
