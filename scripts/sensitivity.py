#!/usr/bin/env python3
"""单参数敏感性扫描：改模型里一个数，重复求解，出 CSV + SVG 曲线 + 翻转点。

只回答三件事：参数动多少、目标值怎么变、从哪一点开始结构变了。
不替你挑参数，不给「建议取值」，不插值平滑（平滑会掩盖翻转点）。

需要 numpy + scipy（要真求解）；验解请用 check_solution.py，那个不需要求解器。

用法：
    python sensitivity.py model.json --sweep "cons.cap_0.ub=10:60:7" \
        --time-limit 30 --out results/sens.csv --svg figures/sens.svg

参数地址（只支持这 5 种）：
    vars.<名>.obj / vars.<名>.lb / vars.<名>.ub
    cons.<名>.lb / cons.<名>.ub / cons.<名>.terms.<变量>

扫描区间：`a:b:n`（含两端等距 n 点，n≥2）或 `a,b,c`（显式列表）。

退出码：0 正常；2 全部扫描点不可行（仍写出 CSV）；3 输入或环境错误。
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

EXIT_OK, EXIT_BAD, EXIT_INPUT = 0, 2, 3
COLUMNS = ["param", "value", "status", "obj", "bound", "gap", "nodes", "time", "sol_hash"]


def fail(msg: str) -> "NoReturn":  # noqa: F821
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(EXIT_INPUT)


# ---------------------------------------------------------------- 参数地址

def addresses(spec: dict) -> list[str]:
    out = []
    for n in spec.get("vars", {}):
        out += [f"vars.{n}.obj", f"vars.{n}.lb", f"vars.{n}.ub"]
    for c in spec.get("cons") or []:
        nm = c.get("name")
        out += [f"cons.{nm}.lb", f"cons.{nm}.ub"]
        for vn in (c.get("terms") or {}):
            out.append(f"cons.{nm}.terms.{vn}")
    return out


def set_param(spec: dict, addr: str, value: float, avail: list[str]) -> None:
    parts = addr.split(".")
    try:
        if len(parts) == 3 and parts[0] == "vars" and parts[2] in ("obj", "lb", "ub"):
            spec["vars"][parts[1]][parts[2]] = value
        elif len(parts) == 3 and parts[0] == "cons" and parts[2] in ("lb", "ub"):
            for c in spec["cons"]:
                if c.get("name") == parts[1]:
                    c[parts[2]] = value
                    return
            raise KeyError(parts[1])
        elif len(parts) == 4 and parts[0] == "cons" and parts[2] == "terms":
            for c in spec["cons"]:
                if c.get("name") == parts[1]:
                    c["terms"][parts[3]] = value
                    return
            raise KeyError(parts[1])
        else:
            raise KeyError(addr)
    except (KeyError, TypeError):
        tail = "、".join(avail[:8]) + (" …" if len(avail) > 8 else "")
        fail(f"参数地址不存在或写法不支持：{addr}\n可用地址（共 {len(avail)} 个）：{tail}")


def parse_sweep(text: str) -> tuple[str, list[float]]:
    if "=" not in text:
        fail(f"--sweep 要写成 `地址=a:b:n` 或 `地址=a,b,c`，收到：{text}")
    addr, rng = text.split("=", 1)
    addr, rng = addr.strip(), rng.strip()
    try:
        if ":" in rng:
            a, b, n = rng.split(":")
            vals = [float(a) + (float(b) - float(a)) * i / (int(n) - 1) for i in range(int(n))]
            if int(n) < 2:
                fail("`a:b:n` 的 n 至少为 2")
        else:
            vals = [float(x) for x in rng.split(",") if x.strip()]
    except ValueError as e:
        fail(f"扫描区间解析失败（{e}）：{rng}")
    if not vals:
        fail("扫描区间为空")
    if any(math.isinf(v) for v in vals):
        fail("扫描区间里不能有 inf")
    return addr, vals


# ---------------------------------------------------------------- 求解

def load_lab():
    """延迟导入 milp_lab：缺 scipy 时给一句人话，而不是抛 ImportError 栈。"""
    try:
        import numpy  # noqa: F401
        import scipy  # noqa: F401
    except ImportError as e:
        print(f"❌ sensitivity 需要 numpy + scipy 才能求解（{e}）。", file=sys.stderr)
        print("   只验解不需要求解器：python scripts/check_solution.py model.json sol.json", file=sys.stderr)
        raise SystemExit(EXIT_INPUT)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import milp_lab  # noqa: WPS433
    return milp_lab


def sol_hash(x: dict) -> str:
    """解的结构指纹 = 非零变量集合（不含数值）。

    只看「哪些变量被用上了」，不看取了多少：否则参数一动、x 跟着线性变，
    每一步都会被误判成结构翻转（实测 lb 从 0.8 扫到 1.0 会报 4 个假翻转）。
    """
    if not x:
        return ""
    support = sorted(k for k, v in x.items() if abs(float(v)) > 1e-9)
    return hashlib.md5(repr(support).encode("utf-8")).hexdigest()[:12]


def scan(spec: dict, addr: str, values: list[float], time_limit: float,
         gap: float, lab) -> list[dict]:
    rows = []
    for v in values:
        one = copy.deepcopy(spec)
        set_param(one, addr, v, addresses(spec))
        m = lab.Model(one)
        try:
            r = lab.solve(m, "auto", False, time_limit, gap)
        except SystemExit as e:
            raise SystemExit(e.code if isinstance(e.code, int) else EXIT_INPUT)
        obj = r.get("objective")
        rows.append({
            "param": addr,
            "value": round(v, 6),
            "status": r.get("status") or "OTHER",
            "obj": None if obj is None else round(float(obj), 6),
            "bound": r.get("dual_bound"),
            "gap": r.get("mip_gap"),
            "nodes": r.get("nodes"),
            "time": round(float(r.get("runtime") or 0.0), 3),
            "sol_hash": sol_hash(r.get("x") or {}),
        })
    return rows


# ---------------------------------------------------------------- 翻转点

def detect_flips(rows: list[dict]) -> list[dict]:
    """启发式：结构变化 / 斜率突变 / 状态切换。LIMIT 点不参与斜率，但仍参与状态判定。"""
    slopes = []
    for a, b in zip(rows, rows[1:]):
        if a["obj"] is not None and b["obj"] is not None \
                and a["status"] == "OPTIMAL" and b["status"] == "OPTIMAL":
            dv = b["value"] - a["value"]
            if abs(dv) > 1e-12:
                slopes.append(abs((b["obj"] - a["obj"]) / dv))
    med = statistics.median(slopes) if slopes else 0.0

    flips = []
    for a, b in zip(rows, rows[1:]):
        kinds = []
        if a["status"] != b["status"]:
            kinds.append("status")
        if a["status"] == "OPTIMAL" and b["status"] == "OPTIMAL" \
                and a["sol_hash"] and b["sol_hash"] and a["sol_hash"] != b["sol_hash"]:
            kinds.append("structure")
            if a["obj"] is not None and b["obj"] is not None \
                    and abs(b["obj"] - a["obj"]) <= max(1e-9, 1e-6 * abs(a["obj"])):
                kinds.append("degenerate")
        if a["obj"] is not None and b["obj"] is not None \
                and a["status"] == "OPTIMAL" and b["status"] == "OPTIMAL" \
                and med > 1e-12:
            dv = b["value"] - a["value"]
            if abs(dv) > 1e-12 and abs((b["obj"] - a["obj"]) / dv) > 3 * med:
                kinds.append("slope")
        if kinds:
            flips.append({"between": [a["value"], b["value"]], "at": b["value"], "kind": kinds})
    return flips


# ---------------------------------------------------------------- 输出

def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r[k] is None else r[k]) for k in COLUMNS})


def _scale(vmin: float, vmax: float, lo: float, hi: float, v: float) -> float:
    if abs(vmax - vmin) < 1e-12:
        return (lo + hi) / 2
    return lo + (v - vmin) / (vmax - vmin) * (hi - lo)


def write_svg(path: Path, rows: list[dict], flips: list[dict], param: str) -> None:
    W, H = 680, 380
    L, R, T, B = 78, 622, 52, 300
    pts = [(r["value"], r["obj"]) for r in rows if r["obj"] is not None]
    path.parent.mkdir(parents=True, exist_ok=True)

    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" '
        f'role="img"><title>敏感性扫描 {param}</title>'
        f'<desc>参数 {param} 的扫描曲线，标注结构翻转点与不可行区间</desc>'
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>'
    )
    axis = (
        f'<line x1="{L}" y1="{T}" x2="{L}" y2="{B}" stroke="#444441" stroke-width="0.8"/>'
        f'<line x1="{L}" y1="{B}" x2="{R}" y2="{B}" stroke="#444441" stroke-width="0.8"/>'
        f'<text x="{L - 10}" y="{T - 12}" font-size="11" fill="#5F5E5A" '
        f'font-family="system-ui,sans-serif">obj</text>'
    )
    tail = (
        f'<text x="{(L + R) / 2}" y="{B + 42}" text-anchor="middle" font-size="12" '
        f'fill="#5F5E5A" font-family="system-ui,sans-serif">{param}</text></svg>'
    )

    if not pts:
        body = (axis + f'<text x="{(L + R) / 2}" y="{(T + B) / 2}" text-anchor="middle" '
                f'font-size="14" fill="#A32D2D" font-family="system-ui,sans-serif">'
                f'全部扫描点不可行（INFEASIBLE），无曲线可画</text>')
        path.write_text(head + body + tail, encoding="utf-8")
        return

    vmin = min(r["value"] for r in rows)
    vmax = max(r["value"] for r in rows)
    objs = [o for _, o in pts]
    omin, omax = min(objs), max(objs)
    pad = (omax - omin) * 0.08 or (abs(omax) * 0.08 or 1.0)
    ymin, ymax = omin - pad, omax + pad

    def X(v: float) -> float:
        return _scale(vmin, vmax, L, R, v)

    def Y(o: float) -> float:
        return _scale(ymin, ymax, B, T, o)

    ticks = []
    for i in range(5):
        v = vmin + (vmax - vmin) * i / 4
        ticks.append(f'<line x1="{X(v):.1f}" y1="{B}" x2="{X(v):.1f}" y2="{B + 5}" '
                     f'stroke="#888780" stroke-width="0.8"/>'
                     f'<text x="{X(v):.1f}" y="{B + 18}" text-anchor="middle" font-size="10" '
                     f'fill="#5F5E5A" font-family="system-ui,sans-serif">{v:g}</text>')
        o = ymin + (ymax - ymin) * i / 4
        ticks.append(f'<line x1="{L - 5}" y1="{Y(o):.1f}" x2="{L}" y2="{Y(o):.1f}" '
                     f'stroke="#888780" stroke-width="0.8"/>'
                     f'<text x="{L - 8}" y="{Y(o) + 4:.1f}" text-anchor="end" font-size="10" '
                     f'fill="#5F5E5A" font-family="system-ui,sans-serif">{o:.4g}</text>')

    runs, cur = [], []
    for r in rows:
        if r["obj"] is None:
            if cur:
                runs.append(cur)
                cur = []
        else:
            cur.append((X(r["value"]), Y(r["obj"])))
    if cur:
        runs.append(cur)
    lines = ""
    for run in runs:
        if len(run) >= 2:
            pts_attr = " ".join(f"{x:.1f},{y:.1f}" for x, y in run)
            lines += (f'<polyline points="{pts_attr}" fill="none" stroke="#185FA5" '
                      f'stroke-width="1.5"/>')
        else:
            x, y = run[0]
            lines += (f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x:.1f}" y2="{y:.1f}" '
                      f'stroke="#185FA5" stroke-width="2"/>')

    dots = "".join(f'<circle class="pt" cx="{X(r["value"]):.1f}" cy="{Y(r["obj"]):.1f}" r="3" '
                   f'fill="#185FA5"/>' for r in rows if r["obj"] is not None)

    marks = ""
    for f in flips:
        x = X(f["at"])
        marks += (f'<line x1="{x:.1f}" y1="{T}" x2="{x:.1f}" y2="{B}" stroke="#D85A30" '
                  f'stroke-width="0.8" stroke-dasharray="4 3"/>'
                  f'<text x="{x:.1f}" y="{T - 6}" text-anchor="middle" font-size="10" '
                  f'fill="#993C1D" font-family="system-ui,sans-serif">flip@{f["at"]:g}</text>')
    infeas = [r for r in rows if r["status"] != "OPTIMAL" and r["obj"] is None]
    note = ""
    if infeas:
        note = (f'<text x="{L + 8}" y="{B - 8}" font-size="11" fill="#993C1D" '
                f'font-family="system-ui,sans-serif">INFEASIBLE: {len(infeas)} 个扫描点（曲线断口）</text>')

    path.write_text(head + axis + "".join(ticks) + lines + dots + marks + note + tail, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="单参数敏感性扫描：CSV + SVG 曲线 + 翻转点（只报事实，不给建议取值）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='示例：python sensitivity.py model.json --sweep "cons.cap_0.ub=10:60:7" \\\n'
               '        --time-limit 30 --out results/sens.csv --svg figures/sens.svg')
    ap.add_argument("model", help="模型 JSON（与 milp_lab.py 同格式）")
    ap.add_argument("--sweep", required=True, metavar="地址=区间",
                    help="如 cons.cap_0.ub=10:60:7 或 vars.x0.obj=1,2,4")
    ap.add_argument("--out", default=None, help="CSV 输出路径（默认 results/sens_<参数>.csv）")
    ap.add_argument("--svg", default=None, help="SVG 输出路径（默认 figures/sens_<参数>.svg）")
    ap.add_argument("--time-limit", type=float, default=30.0, help="单点时限（秒，默认 30）")
    ap.add_argument("--gap", type=float, default=1e-4, help="单点 gap 目标（默认 1e-4）")
    args = ap.parse_args()

    p = Path(args.model)
    if not p.exists():
        fail(f"找不到模型文件：{p}")
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        fail(f"{p} 不是合法 JSON（第 {e.lineno} 行）：{e.msg}")
    if not isinstance(spec, dict) or not spec.get("vars"):
        fail("模型必须是对象且含 vars")

    addr, values = parse_sweep(args.sweep)
    lab = load_lab()
    rows = scan(spec, addr, values, args.time_limit, args.gap, lab)
    flips = detect_flips(rows)

    safe = addr.replace(".", "_")
    csv_path = Path(args.out) if args.out else Path("results") / f"sens_{safe}.csv"
    svg_path = Path(args.svg) if args.svg else Path("figures") / f"sens_{safe}.svg"
    write_csv(csv_path, rows)
    write_svg(svg_path, rows, flips, addr)

    ok = [r for r in rows if r["obj"] is not None]
    print(f"扫描：{addr}　{len(rows)} 点　可行 {len(ok)} / 不可行 {len(rows) - len(ok)}")
    if ok:
        vals = [r["obj"] for r in ok]
        print(f"目标值：{min(vals):g} ~ {max(vals):g}")
    if flips:
        print(f"翻转点 {len(flips)} 个（启发式：结构 / 斜率 ×3 / 状态切换）：")
        for f in flips:
            lo, hi = f["between"]
            print(f" · {f['at']:g}　{'+'.join(f['kind'])}　区间 [{lo:g}, {hi:g}]")
    else:
        print("翻转点：0 个（扫描区间内结构未变）")
    print(f"CSV → {csv_path}")
    print(f"SVG → {svg_path}")
    if not ok:
        print("⚠️  全部扫描点不可行：曲线为空，请检查区间是否落在可行域外。")
        return EXIT_BAD
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
