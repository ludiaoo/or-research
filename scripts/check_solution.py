#!/usr/bin/env python3
"""通用独立校验器：拿模型 + 解，判定可行性并逐项报违约。

与求解器完全解耦（不 import numpy / scipy / gurobipy），因此「验解」不需要求解环境。
与 `milp_lab.py check` 是两套独立实现，用同一批 fixture 互相对撞（tests/test_tools.py）。

用法：
    python check_solution.py model.json sol.json [--tol 1e-6] [--json]

输入契约：
    model.json  与 milp_lab.py 同格式：{"name","sense","vars":{名:{type,obj,lb,ub}},
                "cons":[{"name","terms":{变量:系数},"lb","ub"}]}
    sol.json    {"vars": {变量: 值}}，obj 可选（给了就与重算比对）；
               也接受 milp_lab solve --out 的原样输出 {"x": {...}, "objective": ...}

退出码：0 可行；2 不可行；3 输入格式错误。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

INF = float("inf")
EXIT_OK, EXIT_BAD, EXIT_INPUT = 0, 2, 3


def die(msg: str) -> "NoReturn":  # noqa: F821
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(EXIT_INPUT)


def load_json(path: str, label: str) -> dict:
    p = Path(path)
    if not p.exists():
        die(f"找不到{label}：{p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"{p} 不是合法 JSON（第 {e.lineno} 行第 {e.colno} 列）：{e.msg}")
    if not isinstance(data, dict):
        die(f"{label}顶层必须是对象，收到 {type(data).__name__}")
    return data


def build_model(spec: dict) -> dict:
    """解析成 {vars:[{name,type,obj,lb,ub}], cons:[{name,terms,lb,ub}], sense}。

    默认值与 milp_lab.Model 保持一致：bin→[0,1]、int→[0,inf]、cont→[-inf,inf]；
    约束缺 lb/ub 时分别为 -inf / inf。
    """
    raw = spec.get("vars")
    if not raw:
        die("模型缺少 vars")
    items = raw.items() if isinstance(raw, dict) else [(v.get("name"), v) for v in raw]
    vars_ = []
    for name, v in items:
        if not name:
            die("模型里有变量缺 name")
        t = str(v.get("type") or "cont").lower()
        if t not in ("bin", "int", "cont"):
            die(f"变量 {name} 的 type 非法：{t}（只能是 bin / int / cont）")
        lb = v.get("lb", 0.0 if t in ("bin", "int") else -INF)
        ub = v.get("ub", 1.0 if t == "bin" else INF)
        vars_.append({"name": str(name), "type": t, "obj": float(v.get("obj", 0.0)),
                      "lb": float(lb), "ub": float(ub)})
    names = [x["name"] for x in vars_]
    if len(set(names)) != len(names):
        die("变量名有重复")
    known = set(names)

    cons = []
    for k, c in enumerate(spec.get("cons") or []):
        nm = str(c.get("name") or f"c{k}")
        terms = c.get("terms") or {}
        for vn in terms:
            if vn not in known:
                die(f"约束 {nm} 引用了不存在的变量 {vn}")
        cons.append({"name": nm, "terms": {k2: float(v2) for k2, v2 in terms.items()},
                     "lb": float(c.get("lb", -INF)), "ub": float(c.get("ub", INF))})
    return {"sense": str(spec.get("sense") or "min").lower(),
            "name": str(spec.get("name") or "model"), "vars": vars_, "cons": cons}


def fmt(v: float) -> str:
    if math.isinf(v):
        return "inf" if v > 0 else "-inf"
    return f"{v:.6f}".rstrip("0").rstrip(".") or "0"


def check(model: dict, sol: dict, tol: float) -> dict:
    # 认三种解格式，避免「解出来了却喂不进校验器」：
    #   {"vars": {...}}            本工具的规范写法
    #   {"x": {...}}               milp_lab solve --out 的原样输出
    #   {...}                      裸的 {变量: 值}
    if isinstance(sol.get("vars"), dict):
        raw = sol["vars"]
    elif isinstance(sol.get("x"), dict):
        raw = sol["x"]
    elif isinstance(sol, dict):
        raw = sol
    else:
        raw = None
    if not isinstance(raw, dict):
        die("解文件格式应为 {\"vars\": {变量: 值}}（也接受 milp_lab 的 {\"x\": ...}）")
    x, unknown = {}, []
    for k, v in raw.items():
        try:
            x[str(k)] = float(v)
        except (TypeError, ValueError):
            die(f"解里变量 {k} 的值不是数值：{v!r}")

    known = {v["name"] for v in model["vars"]}
    unknown = sorted(set(x) - known)
    missing = [v["name"] for v in model["vars"] if v["name"] not in x]

    violations = []
    for n in missing:
        violations.append({"code": "MISSING_VAR", "name": n,
                           "detail": "模型有、解里没有；按 0 参与约束计算"})
    for n in unknown:
        violations.append({"code": "UNKNOWN_VAR", "name": n,
                           "detail": "解里有、模型没有（口径可能混了）"})

    for v in model["vars"]:
        n = v["name"]
        if n not in x:
            continue
        val = x[n]
        if val < v["lb"] - tol or val > v["ub"] + tol:
            violations.append({"code": "BOUND", "name": n, "lhs": val,
                               "bound": [v["lb"], v["ub"]],
                               "detail": f"取值 {fmt(val)} 超出 [{fmt(v['lb'])}, {fmt(v['ub'])}]"})
        if v["type"] == "bin":
            gap = min(abs(val), abs(val - 1.0))
        elif v["type"] == "int":
            gap = abs(val - round(val))
        else:
            gap = 0.0
        if gap > tol:
            violations.append({"code": "INTEGRALITY", "name": n, "lhs": val,
                               "detail": f"整型量取 {fmt(val)}，偏离 {gap:.3e}"})

    for c in model["cons"]:
        lhs = sum(coef * x.get(vn, 0.0) for vn, coef in c["terms"].items())
        viol = max(c["lb"] - lhs, lhs - c["ub"], 0.0)
        if viol > tol:
            violations.append({"code": "CONS", "name": c["name"], "lhs": lhs,
                               "bound": [c["lb"], c["ub"]], "violation": viol,
                               "detail": f"左端 {fmt(lhs)}，区间 [{fmt(c['lb'])}, {fmt(c['ub'])}]，违反 {viol:.3e}"})

    obj = sum(v["obj"] * x.get(v["name"], 0.0) for v in model["vars"])
    # 目标值字段：obj（本工具）/ objective（milp_lab --out）
    given_raw = sol.get("obj", sol.get("objective"))
    if given_raw is not None:
        try:
            given = float(given_raw)
            denom = max(1.0, abs(obj))
            if abs(given - obj) / denom > tol:
                violations.append({"code": "OBJ_MISMATCH", "lhs": obj,
                                   "detail": f"解里写 {fmt(given)}，按模型重算 {fmt(obj)}"
                                             f"（相对差 {abs(given - obj) / denom:.2e}）"})
        except (TypeError, ValueError):
            die(f"解里的 obj 不是数值：{given_raw!r}")

    blocking = [v for v in violations if v["code"] != "OBJ_MISMATCH"]
    return {"model": model["name"], "sense": model["sense"],
            "feasible": not blocking, "obj": obj,
            "n_vars": len(model["vars"]), "n_cons": len(model["cons"]),
            "violations": violations}


def print_result(res: dict, tol: float) -> None:
    print(f"校验：{res['model']}　变量 {res['n_vars']}　约束 {res['n_cons']}　容差 {tol:g}")
    print(f"目标值（按模型重算）：{fmt(res['obj'])}")
    if res["feasible"]:
        print("可行 ✅")
    else:
        print(f"不可行 ❌（{sum(1 for v in res['violations'] if v['code'] != 'OBJ_MISMATCH')} 项违约）")
    for v in res["violations"]:
        name = v.get("name") or ""
        head = f"{v['code']}:{name}" if name else v["code"]
        print(f" · {head} {v['detail']}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="通用独立校验器（不调用求解器）：判定一个解是否满足模型约束与整数性",
        epilog="示例：python check_solution.py model.json sol.json --json",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", help="模型 JSON（与 milp_lab.py 同格式）")
    ap.add_argument("solution", help="解 JSON：{\"vars\": {变量: 值}} 或 milp_lab 的 {\"x\": ...}")
    ap.add_argument("--tol", type=float, default=1e-6, help="违约容差（默认 1e-6）")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = ap.parse_args()

    model = build_model(load_json(args.model, "模型文件"))
    sol = load_json(args.solution, "解文件")
    res = check(model, sol, args.tol)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print_result(res, args.tol)
    return EXIT_OK if res["feasible"] else EXIT_BAD


if __name__ == "__main__":
    raise SystemExit(main())
