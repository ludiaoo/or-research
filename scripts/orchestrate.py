#!/usr/bin/env python3
"""编排执行层：发票据、收回执、判失效。纯标准库。

它**不派 agent**——派发由编排者（会话）按 `agents/*.md` 执行。本脚本管的是契约：
票据里只有文件路径（没有自由文本通道），回执必须过 schema / 隔离 / 只读 / 一致性四关，
每个门最多派两次，失效回执不能用来过门。

用法：
    python orchestrate.py dispatch   --study <目录> --stage 2 --role auditor
    python orchestrate.py receipt    --study <目录> --stage 2 --role auditor \
        --file /tmp/r.json [--canary XXX] [--expect-hash "02_模型卡.md=<sha256>"]
    python orchestrate.py status     --study <目录> [--strict] [--json]
    python orchestrate.py invalidate --study <目录> --from 2

退出码：0 通过；2 拒收/不合格；4 status --strict 发现缺回执或回执失效；3 参数错误。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROLES = ("modeler", "solver", "auditor", "reporter")
STAGE_ROLES = {
    0: ("auditor",),
    1: ("modeler", "auditor"),
    2: ("modeler", "auditor"),
    3: ("solver", "auditor"),
    4: ("solver", "auditor"),
    5: ("solver", "auditor"),
    6: ("reporter", "auditor"),
    7: ("reporter", "auditor"),
}
STAGE_FILES = [
    "00_问题界定.md", "01_可行解.md", "02_模型卡.md", "03_算例与基线.md",
    "04_精确解与下界.md", "05_算法设计.md", "06_计算实验.md", "07_交付与结论.md",
]
ALLOW = {
    0: ["00_问题界定.md"],
    1: ["00_问题界定.md", "01_可行解.md"],
    2: ["00_问题界定.md", "01_可行解.md", "02_模型卡.md"],
    3: ["02_模型卡.md", "03_算例与基线.md"],
    4: ["02_模型卡.md", "03_算例与基线.md", "04_精确解与下界.md"],
    5: ["02_模型卡.md", "04_精确解与下界.md", "05_算法设计.md"],
    6: ["04_精确解与下界.md", "05_算法设计.md", "06_计算实验.md"],
    7: ["06_计算实验.md", "07_交付与结论.md"],
}
FORBID = [
    "results/agents/（其他阶段/上一次的回执）",
    "编排者与上游角色的对话、推理过程、结论摘要",
    "agents/（角色文件由编排者持有）",
]
MAX_DISPATCH = 2
EXIT_OK, EXIT_BAD, EXIT_INPUT, EXIT_GATE = 0, 2, 3, 4

QUESTION_RE = re.compile(r"(请确认|是否需要|要不要|您希望|请说明|请您|能否告知|是否同意)")
NEXT_PREFIX = ("过门", "退回", "等用户")
CEX_KINDS = ("none", "bound", "constraint", "objective", "structure")


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def die(msg: str, code: int = EXIT_BAD) -> "NoReturn":  # noqa: F821
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(code)


def meta_dir(study: Path) -> Path:
    d = study / ".orchestration"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_json(p: Path, default: dict) -> dict:
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def save_json(p: Path, data: dict) -> None:
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def resolve(study: Path, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else (study / p)


SKILL_ROOT = Path(__file__).resolve().parents[1]


def resolve_any(study: Path, rel: str) -> Path:
    """先按研究目录解析，找不到再按技能根目录解析（references/ 在技能根下）。"""
    p = Path(rel)
    if p.is_absolute():
        return p
    cand = study / p
    return cand if cand.exists() else (SKILL_ROOT / p)


# ---------------------------------------------------------------- dispatch

def cmd_dispatch(args: argparse.Namespace) -> int:
    if getattr(args, "note", None):
        die("票据不接受自由文本（--note）。派发只能给文件路径——"
            "任何摘要都会把上游推理漏进审查上下文，隔离就破了。")
    study = Path(args.study).resolve()
    stage, role = args.stage, args.role
    if not 0 <= stage < len(STAGE_FILES):
        die(f"阶段号须在 0–{len(STAGE_FILES) - 1}", EXIT_INPUT)
    if role not in ROLES:
        die(f"未知角色：{role}；可选 {', '.join(ROLES)}", EXIT_INPUT)
    if role not in STAGE_ROLES[stage]:
        die(f"阶段 {stage} 不派 {role}（该阶段角色：{', '.join(STAGE_ROLES[stage])}）")

    allow = [STAGE_FILES[stage]] + [f for f in ALLOW[stage] if f != STAGE_FILES[stage]]
    allow.append("references/阶段门判据.md")
    allow = list(dict.fromkeys(allow))
    missing = [f for f in allow if not resolve_any(study, f).exists()]
    if missing:
        die("派发前缺文件，先补齐上游再派：" + "、".join(missing))

    book = load_json(meta_dir(study) / "dispatch.json", {"counts": {}, "log": []})
    key = f"{stage}:{role}"
    used = int(book["counts"].get(key, 0))
    if used >= MAX_DISPATCH:
        die(f"Stage {stage} / {role} 已派发 {used} 次（上限 {MAX_DISPATCH}）。\n"
            "   反复派发不等于做出来——停下来，把缺的工件补上或向用户报告。")
    book["counts"][key] = used + 1
    book["log"].append({"at": now(), "stage": stage, "role": role})
    save_json(meta_dir(study) / "dispatch.json", book)

    print(json.dumps({
        "ticket": key,
        "stage": stage,
        "role": role,
        "attempt": used + 1,
        "allow": allow,
        "forbid": FORBID,
        "role_file": f"agents/{role}.md",
    }, ensure_ascii=False, indent=2))
    print(f"\n第 {used + 1}/{MAX_DISPATCH} 次派发。把 allow 里的路径交给 {role}；"
          "回执用 receipt 收件。", file=sys.stderr)
    return EXIT_OK


# ---------------------------------------------------------------- receipt

def _scan_text(text: str, canary: str | None) -> str | None:
    if canary and canary in text:
        return canary
    return None


def validate_receipt(study: Path, stage: int, role: str, data: dict,
                     canary: str | None) -> list[str]:
    problems = []
    for k in ("stage", "role", "ok", "artifacts", "missing", "next"):
        if k not in data:
            problems.append(f"回执缺字段 {k}")
    if problems:
        return problems
    if data["stage"] != stage:
        problems.append(f"回执 stage={data['stage']} 与派发 {stage} 不一致")
    if data["role"] != role:
        problems.append(f"回执 role={data['role']!r} 与派发 {role!r} 不一致")
    if not isinstance(data["ok"], bool):
        problems.append("ok 必须是布尔")
    if not isinstance(data["artifacts"], list):
        problems.append("artifacts 必须是列表")
    if not isinstance(data["missing"], list):
        problems.append("missing 必须是列表")

    arts = [a for a in data.get("artifacts") or [] if str(a).strip()]
    if not arts:
        problems.append("artifacts 为空 —— 空手签字不算审查")
    for a in arts:
        if not resolve_any(study, str(a)).exists():
            problems.append(f"回执声称的工件不存在：{a}")

    missing = [m for m in data.get("missing") or [] if str(m).strip()]
    ok = data.get("ok") is True
    if ok and missing:
        problems.append("ok=true 但 missing 非空（自相矛盾）")
    if not ok and not missing:
        problems.append("ok=false 却没说缺什么（missing 为空）")

    cex = data.get("counterexample")
    if cex is not None:
        if not isinstance(cex, dict) or not cex.get("kind"):
            problems.append("counterexample 必须是 {kind, detail} 或 null")
        elif cex.get("kind") not in CEX_KINDS:
            problems.append(f"counterexample.kind 非法：{cex.get('kind')}；"
                            f"可选 {', '.join(CEX_KINDS)}")
        elif ok and cex.get("kind") != "none":
            problems.append("给了反例却标 ok=true —— 要么改判 ok=false，要么把 kind 写成 none")

    nxt = str(data.get("next") or "")
    if not nxt.startswith(NEXT_PREFIX):
        problems.append("next 只能以「过门 / 退回 / 等用户」开头，实际：" + (nxt or "（空）"))
    for field, text in (("missing", " ".join(missing)), ("next", nxt)):
        hit = QUESTION_RE.search(text)
        if hit:
            problems.append(f"{field} 里向用户提问（命中「{hit.group(1)}」）——"
                            "缺信息写进 missing，由编排者决定退到哪一步")

    if role == "auditor":
        ev = data.get("evidence") or {}
        if ev.get("audit_exit") not in (0, 4):
            problems.append("auditor 回执必须带 evidence.audit_exit（0 或 4），"
                            "用来证明真跑了 audit --strict")

    if canary:
        hit = _scan_text(json.dumps(data, ensure_ascii=False), canary)
        if hit:
            problems.append("回执正文出现 canary —— 审查读到了编排者的上下文，隔离失效")
        for a in arts:
            p = resolve_any(study, str(a))
            if p.is_file():
                try:
                    if canary in p.read_text(encoding="utf-8", errors="ignore"):
                        problems.append(f"工件 {a} 出现 canary —— 隔离失效")
                except OSError:
                    pass
    return problems


def cmd_receipt(args: argparse.Namespace) -> int:
    study = Path(args.study).resolve()
    stage, role = args.stage, args.role
    if not 0 <= stage < len(STAGE_FILES):
        die(f"阶段号须在 0–{len(STAGE_FILES) - 1}", EXIT_INPUT)
    if role not in ROLES:
        die(f"未知角色：{role}", EXIT_INPUT)

    src = Path(args.file)
    if not src.exists():
        die(f"找不到回执文件：{src}", EXIT_INPUT)
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"回执不是合法 JSON（第 {e.lineno} 行）：{e.msg}")

    problems = validate_receipt(study, stage, role, data, args.canary)

    watched = {}
    for item in args.expect_hash or []:
        if "=" not in item:
            die(f"--expect-hash 要写成 `文件=sha256`，收到：{item}", EXIT_INPUT)
        name, want = item.split("=", 1)
        p = resolve(study, name.strip())
        if not p.exists():
            problems.append(f"只读校验的文件不存在：{name.strip()}")
            continue
        got = sha256(p)
        watched[name.strip()] = {"expect": want.strip(), "got": got}
        if got != want.strip():
            problems.append(f"只读约束被破坏：{name.strip()} 在派发后被改过")

    if problems:
        print(f"⛔ 回执不合格（{len(problems)} 项）：", file=sys.stderr)
        for p in problems:
            print(f"   · {p}", file=sys.stderr)
        return EXIT_BAD

    out_dir = study / "results" / "agents"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["_meta"] = {"received_at": now(), "canary_checked": bool(args.canary),
                        "watched": watched}
    dest = out_dir / f"s{stage}_{role}.json"
    save_json(dest, payload)

    book = load_json(meta_dir(study) / "receipts.json", {"log": []})
    book["log"].append({"at": now(), "stage": stage, "role": role, "ok": bool(data["ok"]),
                        "path": str(dest.relative_to(study)), "canary_checked": bool(args.canary)})
    save_json(meta_dir(study) / "receipts.json", book)

    verdict = "过门" if data["ok"] else "不合格"
    print(f"✅ 回执已收：Stage {stage} / {role} → {verdict}（{data['next']}）")
    print(f"   落盘：{dest}")
    if args.canary:
        print(f"   隔离：canary 0 命中")
    return EXIT_OK


# ---------------------------------------------------------------- status

def _receipt_state(study: Path, stage: int, role: str, invalid_from: int,
                   invalid_at: float | None) -> tuple[str, str]:
    p = study / "results" / "agents" / f"s{stage}_{role}.json"
    if not p.exists():
        return "missing", "未派发或未收件"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "stale", "回执损坏"
    doc = study / STAGE_FILES[stage]
    r_mtime = p.stat().st_mtime
    if doc.exists() and r_mtime < doc.stat().st_mtime:
        return "stale", "文档在收件后被改过"
    if invalid_at is not None and stage >= invalid_from and r_mtime < invalid_at:
        return "stale", f"reopen 从 Stage {invalid_from} 起失效"
    return ("ok" if data.get("ok") else "rejected"), str(data.get("next") or "")


def cmd_status(args: argparse.Namespace) -> int:
    study = Path(args.study).resolve()
    inv = load_json(meta_dir(study) / "invalid.json", {})
    invalid_from = int(inv.get("from", 10 ** 6))
    invalid_at = inv.get("at_ts")
    if invalid_at is None and inv.get("at"):
        try:
            invalid_at = datetime.fromisoformat(inv["at"]).timestamp()
        except ValueError:
            invalid_at = None

    rows, bad = [], 0
    for stage, roles in STAGE_ROLES.items():
        for role in roles:
            state, note = _receipt_state(study, stage, role, invalid_from, invalid_at)
            rows.append({"stage": stage, "role": role, "state": state, "note": note})
            if state in ("missing", "stale", "rejected"):
                bad += 1

    if args.json:
        print(json.dumps({"study": str(study), "ok": bad == 0, "receipts": rows},
                         ensure_ascii=False, indent=2))
    else:
        mark = {"ok": "✅", "missing": "⬜", "stale": "⛔", "rejected": "✖"}
        print(f"编排状态：{study.name}")
        print("说明：✅ 可用　⬜ 未收件　⛔ 已失效　✖ 回执判不合格\n")
        for r in rows:
            print(f"{mark[r['state']]} Stage {r['stage']:>2} / {r['role']:<8} {r['note']}")
        print(f"\n合计：{len(rows) - bad} 可用 / {bad} 待处理（共 {len(rows)} 份回执）")
    if bad and args.strict:
        return EXIT_GATE
    return EXIT_OK


# ---------------------------------------------------------------- invalidate

def cmd_invalidate(args: argparse.Namespace) -> int:
    study = Path(args.study).resolve()
    data = {"from": args.from_, "at": now(), "at_ts": time.time(), "note": args.note or ""}
    save_json(meta_dir(study) / "invalid.json", data)
    print(f"⛔ 已作废：Stage {args.from_} 及之后的所有回执（{data['at']}）")
    print("   重跑这些门时需要重新派发；旧回执不能用来过门。")
    return EXIT_OK


# ---------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(
        description="多 agent 编排执行层：票据 / 回执 / 失效（不派 agent，只执行契约）",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("dispatch", help="生成派发票据（只含文件路径）")
    p.add_argument("--study", required=True)
    p.add_argument("--stage", type=int, required=True)
    p.add_argument("--role", required=True, choices=ROLES)
    p.add_argument("--note", default=None, help="（禁用）票据不接受自由文本")
    p.set_defaults(func=cmd_dispatch)

    p = sub.add_parser("receipt", help="收件：校验 schema / 隔离 / 只读 / 一致性")
    p.add_argument("--study", required=True)
    p.add_argument("--stage", type=int, required=True)
    p.add_argument("--role", required=True, choices=ROLES)
    p.add_argument("--file", required=True, help="agent 写出的回执 JSON")
    p.add_argument("--canary", default=None, help="编排者自己的一次性串，用于检测上下文泄漏")
    p.add_argument("--expect-hash", action="append", default=[], metavar="文件=sha256",
                   help="派发前记录的哈希；被改过则拒收")
    p.set_defaults(func=cmd_receipt)

    p = sub.add_parser("status", help="查各阶段回执是否可用/失效")
    p.add_argument("--study", required=True)
    p.add_argument("--strict", action="store_true", help="有缺失或失效时退出码 4")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("invalidate", help="reopen 之后作废 N 及以后的所有回执")
    p.add_argument("--study", required=True)
    p.add_argument("--from", dest="from_", type=int, required=True)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_invalidate)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
