#!/usr/bin/env python3
"""端到端示例：一条命令把 8 道门真跑一遍。

    python examples/e2e/run_demo.py            # 在临时目录跑，不动仓库
    python examples/e2e/run_demo.py --keep     # 保留研究目录，路径打印出来

它做的事（每一步都是真命令，不是演示）：
  0. env_check            环境缺什么
  1. study.py init        建研究目录，铺 8 份骨架
  2. 覆盖 8 份阶段文档     用 examples/e2e/docs/ 里已填好的内容
  3. study.py pass 0..7   逐道过门（Stage 3 显式认下合成数据的三条限制）
  4. study.py audit       33 条断言 + 门记录，应全绿
  5. milp_lab compare     强弱 formulation 的 LP 界对比
  6. milp_lab solve       求最优解
  7. check_solution       独立校验器重算（不调求解器）
  8. trace_matrix         死变量 / 无出处约束
  9. sensitivity          三个参数扫描 + 翻转点二分细化

任何一步非零退出都会让整个脚本失败——所以「跑通了」是真的跑通了。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent.parent
SCRIPTS = SKILL / "scripts"
PY = sys.executable


def run(title: str, *args: str, expect: int | tuple[int, ...] = 0) -> str:
    """跑一条命令并核对退出码；不符合预期就立刻失败。"""
    print(f"\n{'=' * 72}\n▶ {title}\n  $ {' '.join(args)}\n{'-' * 72}")
    p = subprocess.run([PY, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    out = (p.stdout or "").rstrip()
    if out:
        print(out)
    if p.stderr.strip():
        print(p.stderr.rstrip(), file=sys.stderr)
    ok = p.returncode in (expect if isinstance(expect, tuple) else (expect,))
    print(f"  → 退出码 {p.returncode} {'✅' if ok else '❌ 与预期不符'}")
    if not ok:
        exp = expect if isinstance(expect, tuple) else (expect,)
        raise SystemExit(f"步骤失败：{title}（期望 {exp}，实得 {p.returncode}）")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="or-research 端到端示例")
    ap.add_argument("--keep", action="store_true", help="保留研究目录（默认用临时目录跑完即删）")
    ap.add_argument("--root", default=None, help="研究目录的父目录（配合 --keep）")
    args = ap.parse_args()

    tmp = None
    if args.root:
        root = Path(args.root).resolve()
        root.mkdir(parents=True, exist_ok=True)
    elif args.keep:
        root = Path(tempfile.mkdtemp(prefix="or-research-demo-"))
    else:
        tmp = tempfile.TemporaryDirectory(prefix="or-research-demo-")
        root = Path(tmp.name)
    study = root / "demo"
    if study.exists():
        shutil.rmtree(study)

    try:
        # 0 环境自检：缺必需项时退出码 2，这里只警告不中断（示例只需要 scipy）
        run("0 环境自检", str(SCRIPTS / "env_check.py"), expect=(0, 2))

        # 1 建研究目录
        run("1 初始化研究目录（铺 8 份骨架）",
            str(SCRIPTS / "study.py"), "init", "demo", "--root", str(root),
            "--idea", "4 客户 2 车的次日配送分配")

        # 2 用已填好的文档覆盖骨架
        for src in sorted((HERE / "docs").glob("*.md")):
            shutil.copyfile(src, study / src.name)
        print(f"\n{'=' * 72}\n▶ 2 覆盖 8 份阶段文档\n  来源：{HERE / 'docs'}\n{'-' * 72}")
        for f in sorted(study.glob("0*.md")):
            print(f"  · {f.name}")

        # 3 逐道过门
        decisions = {
            0: ["E1=场景+数据", "M1=业务方案", "D1=使用者提供",
                "D5=不删不改（画像无缺失无重复）"],
            1: ["1.1=每客户恰好一次+每车不超8单", "1.2=必须独立于求解器",
                "1.3=构造式贪心（最大客户优先）", "1.4=报错并回退"],
            2: ["2.1=客户到车辆的指派", "2.2=无 Big-M，用真实系数",
                "2.3=聚合容量 vs 逐变量打开", "2.4=全硬约束"],
            3: ["3.1=仓库自带示例文件", "3.2=S/M/L 三档，本轮只跑 S",
                "3.3=无官方参考值，枚举与求解器双向确认", "3.4=单线程/60s/gap=0"],
            4: ["4.1=HiGHS 分支定界", "4.2=time_limit=60, gap=0",
                "4.3=强形式 LP 松弛下界", "4.4=2^4 全枚举对撞"],
            5: ["5.1=不做自研算法", "5.2=车辆下标数组 + O(1) 增量",
                "5.3=只实现构造算子", "5.4=无参数", "5.5=一次构造即终止",
                "5.6=不适用（无自研算法）"],
            6: ["6.1=同数据同求解器同口径", "6.2=n=1 不报统计量",
                "6.3=车0容量/车1容量/车0固定成本", "6.4=保留为断口"],
            7: ["7.1=确定/仅本算例 两级", "7.2=谁/何时/做什么",
                "7.3=5 条含未测项", "7.4=数据+模型+解+命令+产物"],
        }
        notes = {
            0: "入口=场景+数据；数据契约已闭合，边界已声明",
            1: "构造式贪心得 85，独立校验器判可行",
            2: "强弱两套 formulation 实测 LP 界 73.75 / 75.3125",
            3: "合成示例数据，显式认下三条限制",
            4: "MILP 证最优 85，与全枚举一致，LB=75.3125 ≤ z=85",
            5: "本轮不做自研算法，只留构造式贪心规格",
            6: "三个参数扫描完成，翻转点已二分细化",
            7: "结论分级、执行清单、局限与复现包齐备",
        }
        for i in range(8):
            cmd = [str(SCRIPTS / "study.py"), "pass", str(i),
                   "--note", notes[i], "--study", str(study)]
            for d in decisions[i]:
                cmd += ["--decision", d]
            if i == 3:
                cmd.append("--accept-synthetic")   # 算例是合成的，必须显式认下
            run(f"3.{i} 过 Stage {i}", *cmd)

        # 4 门禁盘点
        run("4 门禁盘点（33 条断言 + 门记录）",
            str(SCRIPTS / "study.py"), "audit", "--study", str(study), "--strict")
        run("4b 进度状态",
            str(SCRIPTS / "study.py"), "status", "--study", str(study))

        # 5–9 工件
        run("5 强弱 formulation 对比",
            str(SCRIPTS / "milp_lab.py"), "compare",
            str(HERE / "model_weak.json"), str(HERE / "model_strong.json"),
            "--time-limit", "60", "--gap", "0")
        sol = study / "solution.json"
        run("6 求解（导出解）",
            str(SCRIPTS / "milp_lab.py"), "solve", str(HERE / "model_strong.json"),
            "--quiet", "--time-limit", "60", "--gap", "0", "--out", str(sol))
        run("7 独立校验器重算（不调求解器）",
            str(SCRIPTS / "check_solution.py"), str(HERE / "model_strong.json"), str(sol))
        run("8 追溯矩阵（死变量 / 无出处约束）",
            str(SCRIPTS / "trace_matrix.py"), str(HERE / "model_strong.json"),
            "--rules", str(HERE / "rules.csv"), "--out", str(study / "trace.csv"))
        for addr, tag in (("cons.cap_0.terms.y0=-10:-4:7", "cap0"),
                          ("cons.cap_1.terms.y1=-10:-4:7", "cap1"),
                          ("vars.y0.obj=0:60:7", "fixed")):
            run(f"9 敏感性扫描 {tag}",
                str(SCRIPTS / "sensitivity.py"), str(HERE / "model_strong.json"),
                "--sweep", addr, "--refine", "10",
                "--out", str(study / f"sens_{tag}.csv"),
                "--svg", str(study / f"sens_{tag}.svg"))

        print(f"\n{'=' * 72}")
        print("✅ 端到端跑通：8 道门全部确认，33 条断言全绿，工件齐备。")
        if args.keep or args.root:
            print(f"   研究目录：{study}")
        else:
            print("   （临时目录已自动清理；加 --keep 可保留）")
        print(f"{'=' * 72}")
        return 0
    finally:
        if tmp is not None:
            tmp.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
