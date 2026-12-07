"""R1 门禁单测：证明「阶段门」能拦住空工件，且不误伤合规文档。

运行：python -m unittest tests.test_gates -v
离线、纯标准库、不需要求解器。

用例编号与任务书 D 组对应：
  D1 一句废话的 Stage 2 必须被拒
  D2 pass 7 --force 从 Stage 0 必须被拒
  D3 LB > z 必须判 ❌（证明断言在看数值）
  D4 合规 fixture 必须 8/8 ✅（证明不误报）
  D5 缺阶段文档不得崩栈
  D6 非标准写法的合法公式不得误报
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "scripts" / "study.py"
GOOD = ROOT / "tests" / "fixtures" / "study_good"
STAGE_FILES = [
    "00_问题界定.md", "01_可行解.md", "02_模型卡.md", "03_算例与基线.md",
    "04_精确解与下界.md", "05_算法设计.md", "06_计算实验.md", "07_交付与结论.md",
]
MIN_DECISIONS = [
    ["E1=场景+数据", "M1=业务方案"],
    ["1.1=构造式贪心"], ["2.1=指派"], ["3.1=客户订单"], ["4.1=HiGHS"],
    ["5.1=ALNS"], ["6.1=配对键 instance,seed"], ["7.1=确定/有条件/仅本算例"],
]


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(STUDY), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )


def new_study(tmp: Path, name: str = "demo") -> Path:
    study = tmp / name
    r = run("init", name, "--root", str(tmp), "--idea", "次日配送线路优化")
    assert r.returncode == 0, r.stderr
    return study


def fill(study: Path, source: Path) -> None:
    for f in STAGE_FILES:
        shutil.copyfile(source / f, study / f)


def inject(study: Path, filename: str, sentence: str) -> None:
    """在正文第一小节后插入一句话（模拟「只写了一句废话」）。"""
    p = study / filename
    t = p.read_text(encoding="utf-8")
    i = t.find("## ", t.find("## ") + 3)
    p.write_text(t[:i] + sentence + "\n\n" + t[i:], encoding="utf-8")


class TestAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_D4_合规fixture全绿(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        r = run("pass", "0", "--note", "路线确认", "--decision", "E1=场景+数据",
                "--decision", "M1=业务方案", "--rationale", "业务方案", "--study", str(s))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("audit", "--study", str(s), "--strict")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count("❌"), 0, r.stdout)
        self.assertEqual(r.stdout.count("✅ Stage"), 8, r.stdout)

    def test_M1未采集时只警告不判红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        r = run("audit", "--study", str(s), "--strict")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout.count("❌"), 0, r.stdout)
        self.assertEqual(r.stdout.count("⚠️  Stage"), 2, r.stdout)

    def test_D1_空骨架至少六个阶段判红(self) -> None:
        s = new_study(self.tmp)
        r = run("audit", "--study", str(s))
        self.assertEqual(r.returncode, 0, "默认模式不得拦截，只报告")
        bad = r.stdout.count("❌ Stage")
        self.assertGreaterEqual(bad, 6, r.stdout)
        self.assertIn("缺", r.stdout)

    def test_严格模式返回4(self) -> None:
        s = new_study(self.tmp)
        r = run("audit", "--study", str(s), "--strict")
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_json可解析且字段齐全(self) -> None:
        s = new_study(self.tmp)
        r = run("audit", "--study", str(s), "--json")
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertIn("ok", data)
        self.assertIn("route", data)
        self.assertEqual(len(data["stages"]), 8)
        for st in data["stages"]:
            self.assertIn("idx", st)
            self.assertIn("ok", st)
            self.assertIn("missing", st)
            if not st["ok"]:
                self.assertTrue(st["missing"], f"Stage {st['idx']} 判红却没给缺失项")

    def test_D3_LB大于z必须判红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        p = s / "04_精确解与下界.md"
        t = p.read_text(encoding="utf-8")
        t = re.sub(r"LB = [\d.]+", "LB = 999.9", t, count=1)
        p.write_text(t, encoding="utf-8")
        r = run("audit", "--study", str(s), "--stage", "4", "--strict")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("LB", r.stdout)


    def test_门记录为空必须判红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        p = s / "02_模型卡.md"
        lines = []
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.startswith("| ") and ln.count("|") >= 5:
                cells = [c.strip() for c in ln.strip().strip("|").split("|")]
                if len(cells) >= 4 and cells[3] == "用户":
                    cells[2], cells[3] = "", ""
                    ln = "| " + " | ".join(cells) + " |"
            lines.append(ln)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        r = run("audit", "--study", str(s), "--stage", "2", "--strict")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("决策表", r.stdout)

    def test_D5_缺阶段文档不崩栈(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        (s / STAGE_FILES[4]).unlink()
        r = run("audit", "--study", str(s), "--stage", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("❌", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_D6_纯文本公式不误报(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        p = s / "02_模型卡.md"
        t = p.read_text(encoding="utf-8")
        t = t.replace("min ∑_{i,j,k} d_ij · x_ijk", "min sum d_ij x_ijk（纯文本写法）")
        p.write_text(t, encoding="utf-8")
        r = run("audit", "--study", str(s), "--stage", "2", "--strict")
        self.assertEqual(r.returncode, 0, r.stdout)


    def test_缺追溯矩阵必须判红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        p = s / "02_模型卡.md"
        t = p.read_text(encoding="utf-8")
        head = t.split("## 9. 追溯矩阵", 1)[0]
        tail = t.split("## 本阶段决策与思路", 1)[1]
        p.write_text(head + "## 本阶段决策与思路" + tail, encoding="utf-8")
        r = run("audit", "--study", str(s), "--stage", "2", "--strict")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("§9", r.stdout)

    def test_追溯矩阵漏行必须判红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        p = s / "02_模型卡.md"
        lines = p.read_text(encoding="utf-8").splitlines()
        out, kept = [], 0
        for ln in lines:
            if ln.startswith("| C") and kept >= 2:
                continue
            if ln.startswith("| C"):
                kept += 1
            out.append(ln)
        p.write_text("\n".join(out) + "\n", encoding="utf-8")
        r = run("audit", "--study", str(s), "--stage", "2", "--strict")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("没逐条追溯", r.stdout)


    def test_解释性文字不算约束(self) -> None:
        """「C2 与 C3 在整数解上等价」以 C2 开头，但不是约束条目——不能被数进去。"""
        import importlib.util
        spec = importlib.util.spec_from_file_location("st", ROOT / "scripts" / "study.py")
        m = importlib.util.module_from_spec(spec)
        sys.modules["st"] = m
        spec.loader.exec_module(m)
        block = ("- C1 每客户一次：∑ x = 1\n"
                 "- C2 容量：∑ q·x ≤ Q\n"
                 "- C3 启用一致：x ≤ y\n"
                 "C2 与 C3 在整数解上等价，但 LP 松弛强度不同——见 §6。\n")
        self.assertEqual(len(m._cons_items(block)), 3, "解释性文字被误计成约束了")
        # 真约束的几种写法必须仍被数到
        for line in ("- C1 容量", "* C2 容量", "C1. 容量", "C1：容量",
                     "| C1 | x | 依据 |", "C1 ∑ x = 1"):
            self.assertEqual(len(m._cons_items(line)), 1, f"漏数了真约束：{line}")

    def test_求解器直用路线不判Stage5红(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        run("pass", "0", "--note", "路线确认", "--decision", "E1=场景+数据",
            "--decision", "M1=求解器直用", "--rationale", "只想解快点", "--study", str(s))
        r = run("audit", "--study", str(s), "--stage", "5")
        self.assertEqual(r.returncode, 0)
        self.assertTrue("不适用" in r.stdout or "✅" in r.stdout, r.stdout)


class TestPassGate(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_D2_禁止跨门即使加force(self) -> None:
        s = new_study(self.tmp)
        r = run("pass", "7", "--force", "--note", "全权委托", "--study", str(s))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("reopen", r.stdout + r.stderr)
        st = json.loads((s / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(st["current"], 0)
        self.assertFalse(any(x["status"] == "confirmed" for x in st["stages"]))

    def test_D1_一句废话过不了Stage2(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        for i in range(2):
            r = run("pass", str(i), "--note", "确认", *sum(
                (["--decision", d] for d in MIN_DECISIONS[i]), []), "--study", str(s))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        inject(s, "02_模型卡.md", "模型已经建好了，约束都考虑到了，求解没问题。")
        # 把正文里所有实质内容抹掉，只留那句废话：用骨架覆盖后再插入
        (s / "02_模型卡.md").write_text(
            (Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "study_good"
             / "02_模型卡.md").read_text(encoding="utf-8").replace("min ∑", "（无）")
            .replace("| 弧流（逐条约束） |", "|  |").replace("Big-M 取", "无 M，"),
            encoding="utf-8")
        r = run("pass", "2", "--note", "确认", "--decision", "2.1=指派", "--study", str(s))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("缺", r.stdout)

    def test_force仍可放行但留痕(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        for i in range(2):
            run("pass", str(i), "--note", "确认", *sum(
                (["--decision", d] for d in MIN_DECISIONS[i]), []), "--study", str(s))
        (s / "02_模型卡.md").write_text("模型已经建好了。\n", encoding="utf-8")
        r = run("pass", "2", "--force", "--note", "全权委托", "--study", str(s))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = json.loads((s / "state.json").read_text(encoding="utf-8"))
        self.assertTrue(st["stages"][2]["forced"])

    def test_全流程八门可过(self) -> None:
        s = new_study(self.tmp)
        fill(s, GOOD)
        for i in range(8):
            r = run("pass", str(i), "--note", f"Stage {i} 确认", *sum(
                (["--decision", d] for d in MIN_DECISIONS[i]), []), "--study", str(s))
            self.assertEqual(r.returncode, 0, f"Stage {i}: " + r.stdout + r.stderr)
        r = run("status", "--study", str(s))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.count("✅"), 8, r.stdout)

    def test_status不虚报完成(self) -> None:
        s = new_study(self.tmp)
        r = run("status", "--study", str(s))
        self.assertNotIn("8 道门全部确认", r.stdout)
        self.assertIn("当前门：Stage 0", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
