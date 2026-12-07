#!/usr/bin/env python3
"""环境自检：一条命令告诉你缺什么，而不是等某个脚本中途报错。

检查：Python 版本、必需/可选依赖、求解器许可、高德 key、路径与编码。
纯标准库；不联网（除非加 --check-net）。

用法：
    python env_check.py            # 表格输出，缺必需项时退出码 2
    python env_check.py --json

退出码：0 环境可用；2 缺必需项（Python 版本 / 核心脚本不可导入）。
可选依赖缺失不算失败——它只会让对应功能不可用。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]

# (导入名, 用途, 必需?, 缺失时建议)
DEPS = [
    ("numpy", "milp_lab / sensitivity 的数值栈", False, "pip install numpy"),
    ("scipy", "milp_lab 的 HiGHS 后端、sensitivity 求解", False, "pip install scipy"),
    ("gurobipy", "可选更快的 MILP 后端；solver_bench 硬依赖", False, "pip install gurobipy（需许可）"),
    ("requests", "amap/ 模块（高德接口）", False, "pip install requests"),
]

SCRIPTS = [
    "study.py", "data_profile.py", "check_solution.py", "milp_lab.py",
    "sensitivity.py", "solver_bench.py", "expstats.py", "paired_stats.py",
]


def row(name: str, ok: bool, detail: str, hint: str = "", required: bool = False) -> dict:
    return {"name": name, "ok": ok, "detail": detail, "hint": hint, "required": required}


def check_python() -> dict:
    v = sys.version_info
    ok = (v.major, v.minor) >= (3, 10)
    return row("Python", ok, f"{v.major}.{v.minor}.{v.micro}", "需要 3.10+" if not ok else "", True)


def check_dep(mod: str, purpose: str, required: bool, hint: str) -> dict:
    try:
        m = importlib.import_module(mod)
        ver = getattr(m, "__version__", "")
        return row(mod, True, f"{ver or '已安装'}（{purpose}）", "", required)
    except Exception as e:  # noqa: BLE001
        return row(mod, False, f"未安装（{purpose}）", hint, required)


def check_gurobi_license() -> dict:
    try:
        import gurobipy as gp  # noqa: F401
    except Exception:
        return row("Gurobi 许可", True, "跳过（未装 gurobipy，不影响 HiGHS 路线）")
    try:
        import gurobipy as gp
        env = gp.Env(empty=True)
        env.setParam("OutputFlag", 0)
        env.start()
        env.dispose()
        return row("Gurobi 许可", True, "可用")
    except Exception as e:  # noqa: BLE001
        return row("Gurobi 许可", False, f"gurobipy 已装但许可不可用（{type(e).__name__}）",
                   "只影响 solver_bench 与 gurobi 后端；可继续用 HiGHS")


def check_amap() -> dict:
    names = ("AMAP_KEY", "AMAP_JS_KEY", "AMAP_JS_SECRET")
    got = [n for n in names if os.environ.get(n)]
    if not got:
        env_file = SKILL_DIR / ".env"
        if env_file.exists():
            return row("高德 key", False, f"未在环境变量里，但发现 {env_file}",
                       "amap_client 会读 .env；确认字段名与 .env.example 一致")
        return row("高德 key", False, "未配置", "只影响 amap/ 出图；填 amap/assets/.env")
    return row("高德 key", True, f"已配置 {len(got)}/{len(names)}（{', '.join(got)}）")


def check_scripts() -> dict:
    missing = [s for s in SCRIPTS if not (SKILL_DIR / "scripts" / s).exists()]
    if missing:
        return row("核心脚本", False, f"缺 {len(missing)} 个：{', '.join(missing)}", "技能目录不完整", True)
    return row("核心脚本", True, f"{len(SCRIPTS)} 个齐全", "", True)


def check_mode() -> dict:
    mode = os.environ.get("PYTHONUTF8", "")
    ok = sys.stdout.encoding and sys.stdout.encoding.lower().startswith("utf")
    detail = f"stdout={sys.stdout.encoding or '?'}，PYTHONUTF8={mode or '未设'}"
    return row("编码", bool(ok), detail,
               "Windows 下建议 set PYTHONUTF8=1" if not ok else "")


def check_net() -> dict:
    try:
        import urllib.request
        urllib.request.urlopen("https://restapi.amap.com/v3/staticmap?location=116.39,39.90&zoom=12&size=64*64", timeout=5)
        return row("联网", True, "可访问高德接口")
    except Exception as e:  # noqa: BLE001
        return row("联网", False, f"不可达（{type(e).__name__}）", "断网时用 --no-js 静态页也需先出图")


def main() -> int:
    ap = argparse.ArgumentParser(description="or-research 环境自检")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    ap.add_argument("--check-net", action="store_true", help="额外测一次高德连通性（会联网）")
    args = ap.parse_args()

    checks = [check_python(), check_scripts(), check_mode()]
    checks += [check_dep(m, p, r, h) for m, p, r, h in DEPS]
    checks += [check_gurobi_license(), check_amap()]
    if args.check_net:
        checks.append(check_net())

    required_bad = [c for c in checks if c["required"] and not c["ok"]]
    optional_bad = [c for c in checks if not c["required"] and not c["ok"]]

    if args.json:
        print(json.dumps({"skill_dir": str(SKILL_DIR), "ok": not required_bad,
                          "checks": checks}, ensure_ascii=False, indent=2))
    else:
        print(f"or-research 环境自检　技能目录：{SKILL_DIR}\n")
        for c in checks:
            mark = "✅" if c["ok"] else ("❌" if c["required"] else "⚠️ ")
            print(f"{mark} {c['name']:<14} {c['detail']}")
            if c["hint"] and not c["ok"]:
                print(f"   └─ {c['hint']}")
        print()
        if required_bad:
            print(f"❌ 缺必需项 {len(required_bad)} 个，先补齐再开工。")
        else:
            print("✅ 必需项齐全。", end="")
            if optional_bad:
                print(f"可选依赖缺 {len(optional_bad)} 个（对应功能不可用，其余照常）："
                      + "、".join(c["name"] for c in optional_bad))
            else:
                print("可选依赖也齐全。")
    return 2 if required_bad else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
