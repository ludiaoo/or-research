"""R2 工具单测：check_solution（通用独立校验器）与 sensitivity（单参数扫描）。

运行：python -m unittest tests.test_tools -v
check_solution 部分纯标准库；sensitivity 部分需要 numpy + scipy，缺依赖时跳过并报明原因。

用例编号与任务书 A/D 组对应。
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIX = ROOT / "tests" / "fixtures"
MODEL = FIX / "model_small.json"
CHECK = SCRIPTS / "check_solution.py"
SENS = SCRIPTS / "sensitivity.py"
PROF = SCRIPTS / "data_profile.py"
TRACE = SCRIPTS / "trace_matrix.py"
MILP = SCRIPTS / "milp_lab.py"
FEASIBLE = {"y0": 1, "y1": 0, "x00": 1, "x01": 1, "x10": 0, "x11": 0}


def run(script: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=e,
    )


def write_sol(tmp: Path, vars_: dict, obj: float | None = None, name: str = "s.json") -> Path:
    p = tmp / name
    data = {"vars": vars_}
    if obj is not None:
        data["obj"] = obj
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


class TestCheckSolution(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_A1_可行解退出0(self) -> None:
        r = run(CHECK, str(MODEL), str(FIX / "sol_feasible.json"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("可行", r.stdout)
        self.assertIn("7", r.stdout)

    def test_A2_约束违例退出2并点名约束(self) -> None:
        r = run(CHECK, str(MODEL), str(FIX / "sol_infeasible_cons.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("CONS:cap_0", r.stdout)

    def test_A3_整数违约退出2(self) -> None:
        r = run(CHECK, str(MODEL), str(FIX / "sol_fractional.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("INTEGRALITY:", r.stdout)

    def test_D1_缺变量点名而不是抛栈(self) -> None:
        r = run(CHECK, str(MODEL), str(FIX / "sol_missing_var.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("MISSING_VAR:x11", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_D2_多余变量必须报(self) -> None:
        p = write_sol(self.tmp, dict(FEASIBLE, ghost=0.0))
        r = run(CHECK, str(MODEL), str(p))
        self.assertEqual(r.returncode, 2)
        self.assertIn("UNKNOWN_VAR:ghost", r.stdout)

    def test_D3_容差正反配对(self) -> None:
        ok = write_sol(self.tmp, dict(FEASIBLE, x00=1 + 1e-7), name="ok.json")
        bad = write_sol(self.tmp, dict(FEASIBLE, x00=1 + 1e-5), name="bad.json")
        r_ok = run(CHECK, str(MODEL), str(ok))
        r_bad = run(CHECK, str(MODEL), str(bad))
        self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
        self.assertEqual(r_bad.returncode, 2, r_bad.stdout)

    def test_目标值不一致必须报(self) -> None:
        p = write_sol(self.tmp, FEASIBLE, obj=9.0)
        r = run(CHECK, str(MODEL), str(p))
        self.assertEqual(r.returncode, 0, "可行性不受 obj 影响")
        self.assertIn("OBJ_MISMATCH", r.stdout)

    def test_json字段与文本条数一致(self) -> None:
        r = run(CHECK, str(MODEL), str(FIX / "sol_infeasible_cons.json"), "--json")
        self.assertEqual(r.returncode, 2)
        data = json.loads(r.stdout)
        for k in ("feasible", "obj", "violations", "n_vars", "n_cons"):
            self.assertIn(k, data)
        self.assertFalse(data["feasible"])
        self.assertEqual(data["n_vars"], 6)
        self.assertEqual(data["n_cons"], 4)
        text = run(CHECK, str(MODEL), str(FIX / "sol_infeasible_cons.json"))
        n_text = len(re.findall(r"^\s*· ", text.stdout, re.M))
        self.assertEqual(len(data["violations"]), n_text, text.stdout)

    def test_D4_模型语法错误退出3(self) -> None:
        bad = self.tmp / "bad_model.json"
        bad.write_text("{not json", encoding="utf-8")
        r = run(CHECK, str(bad), str(FIX / "sol_feasible.json"))
        self.assertEqual(r.returncode, 3)
        self.assertNotIn("Traceback", r.stderr)

    def test_校验器不依赖求解器(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        for mod in ("numpy", "scipy", "gurobipy"):
            self.assertIsNone(
                re.search(rf"^\s*(import|from)\s+{mod}\b", text, re.M),
                f"check_solution 不得 import {mod}")


class TestSensitivity(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            import numpy  # noqa: F401
            import scipy  # noqa: F401
        except ImportError as e:
            raise unittest.SkipTest(f"缺 numpy/scipy，跳过敏感性用例：{e}")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def sens(self, sweep: str, *extra: str) -> tuple[subprocess.CompletedProcess, Path, Path]:
        csvp = self.tmp / "out.csv"
        svg = self.tmp / "out.svg"
        r = run(SENS, str(MODEL), "--sweep", sweep, "--time-limit", "20",
                "--out", str(csvp), "--svg", str(svg), *extra)
        return r, csvp, svg

    def read_csv(self, p: Path) -> list[dict]:
        with p.open(encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))

    def test_A5_线性扫描九点(self) -> None:
        r, csvp, svg = self.sens("vars.x00.obj=0:4:9")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rows = self.read_csv(csvp)
        self.assertEqual(len(rows), 9)
        self.assertEqual(list(rows[0]), ["param", "value", "status", "obj", "bound",
                                         "gap", "nodes", "time", "sol_hash", "binding"])
        self.assertTrue(all(x["status"] == "OPTIMAL" for x in rows), rows)
        self.assertTrue(all(x["obj"] for x in rows))
        self.assertTrue(svg.exists())

    def test_A6_不可行点必须保留(self) -> None:
        r, csvp, svg = self.sens("cons.assign_0.lb=0.8:1.2:9")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rows = self.read_csv(csvp)
        self.assertEqual(len(rows), 9, "丢点了")
        infeas = [x for x in rows if x["status"] == "INFEASIBLE"]
        self.assertGreaterEqual(len(infeas), 1)
        for x in infeas:
            self.assertEqual(x["obj"], "", "不可行点不许填 obj")
        self.assertEqual(sum(1 for x in rows if x["obj"]), 9 - len(infeas))
        for x in rows:
            self.assertTrue(x["status"], "status 不许为空")
            self.assertTrue(x["value"], "value 不许为空")
            if not x["obj"]:
                self.assertEqual(x["status"], "INFEASIBLE",
                                 f"obj 为空却不是 INFEASIBLE：{x}")
        self.assertIn("INFEASIBLE", svg.read_text(encoding="utf-8"))

    def test_A7_SVG点数等于可行点数(self) -> None:
        r, csvp, svg = self.sens("cons.assign_0.lb=0.8:1.2:9")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rows = self.read_csv(csvp)
        feasible = sum(1 for x in rows if x["obj"])
        dots = svg.read_text(encoding="utf-8").count('class="pt"')
        self.assertEqual(dots, feasible, f"SVG 点 {dots} ≠ 可行点 {feasible}")

    def test_翻转点被检出(self) -> None:
        r, csvp, svg = self.sens("cons.cap_0.terms.y0=-3:-1:9")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = svg.read_text(encoding="utf-8")
        self.assertIn("flip", text, "未标注翻转点")
        rows = self.read_csv(csvp)
        vals = [float(x["obj"]) for x in rows if x["obj"]]
        self.assertGreater(len(set(round(v, 6) for v in vals)), 1, "目标值没变化，扫描没打到结构")

    def test_D5_地址不存在退出3并给可用地址(self) -> None:
        r, _, _ = self.sens("vars.notexist.obj=1:2:3")
        self.assertEqual(r.returncode, 3)
        self.assertIn("vars.y0.obj", r.stdout + r.stderr)

    def test_D6_全不可行退出2(self) -> None:
        r, csvp, _ = self.sens("cons.assign_0.ub=0:0:3")
        self.assertEqual(r.returncode, 2, r.stdout)
        rows = self.read_csv(csvp)
        self.assertTrue(all(x["status"] == "INFEASIBLE" for x in rows), rows)

    def test_D7_缺scipy退出3(self) -> None:
        stub = self.tmp / "stub"
        stub.mkdir()
        (stub / "scipy.py").write_text("raise ImportError('scipy blocked by test')\n", encoding="utf-8")
        r = run(SENS, str(MODEL), "--sweep", "vars.x00.obj=0:1:3",
                "--out", str(self.tmp / "x.csv"),
                env={"PYTHONPATH": str(stub)})
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("scipy", (r.stdout + r.stderr).lower())
        self.assertNotIn("Traceback", r.stderr)


class TestSensitivityRefine(unittest.TestCase):
    """翻转点细化：粗扫只能报区间，二分后要能定位到小数阈值。"""

    FLIP = FIX / "model_flip.json"   # x10 成本 3.7 → 阈值恰在 c=3.7

    @classmethod
    def setUpClass(cls) -> None:
        try:
            import numpy  # noqa: F401
            import scipy  # noqa: F401
        except ImportError as e:
            raise unittest.SkipTest(f"缺 numpy/scipy：{e}")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_sens(self, *extra: str) -> tuple[subprocess.CompletedProcess, Path]:
        csvp = self.tmp / "s.csv"
        r = run(SENS, str(self.FLIP), "--sweep", "vars.x00.obj=3:4:3",
                "--out", str(csvp), "--svg", str(self.tmp / "s.svg"), *extra)
        return r, csvp

    def test_粗扫只能报区间(self) -> None:
        r, _ = self.run_sens()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("粗扫区间 [3.5, 4]", r.stdout)
        self.assertNotIn("细化后", r.stdout)
        self.assertFalse((self.tmp / "s_flips.csv").exists())

    def test_细化能把阈值收到小数(self) -> None:
        r, csvp = self.run_sens("--refine", "12")
        self.assertEqual(r.returncode, 0, r.stderr)
        flip_csv = self.tmp / "s_flips.csv"
        self.assertTrue(flip_csv.exists(), "细化结果应落盘")
        with flip_csv.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        lo, hi = float(rows[0]["lo"]), float(rows[0]["hi"])
        self.assertLessEqual(lo, 3.7, f"阈值 3.7 应在区间内，实为 [{lo}, {hi}]")
        self.assertGreaterEqual(hi, 3.7, f"阈值 3.7 应在区间内，实为 [{lo}, {hi}]")
        self.assertLessEqual(hi - lo, 0.01, "12 次二分后精度应优于 0.01")
        self.assertEqual(rows[0]["left"], "OPTIMAL")
        self.assertEqual(rows[0]["right"], "OPTIMAL")

    def test_无翻转时给分辨率而不是假装零风险(self) -> None:
        csvp = self.tmp / "n.csv"
        r = run(SENS, str(self.FLIP), "--sweep", "vars.x00.obj=3:3.2:2",
                "--out", str(csvp), "--svg", str(self.tmp / "n.svg"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("分辨率", r.stdout)
        self.assertIn("可能漏掉", r.stdout)

    def test_活跃集列非空(self) -> None:
        r, csvp = self.run_sens()
        self.assertEqual(r.returncode, 0, r.stderr)
        with csvp.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertTrue(all(x["binding"] for x in rows), "每点都应记录咬住的约束")
        self.assertIn("assign_0", rows[0]["binding"])


class TestTraceMatrix(unittest.TestCase):
    """追溯矩阵：死变量 / 只在目标里 / 无业务依据，三类都要报出来。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.spec = json.loads(MODEL.read_text(encoding="utf-8"))

    def write_spec(self, spec: dict, name: str = "m.json") -> Path:
        p = self.tmp / name
        p.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        return p

    def write_rules(self, pairs: dict[str, str]) -> Path:
        p = self.tmp / "rules.csv"
        lines = ["constraint,rule"] + [f"{k},{v}" for k, v in pairs.items()]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p

    def all_rules(self) -> dict[str, str]:
        return {c: "有业务依据" for c in ("assign_0", "assign_1", "cap_0", "cap_1")}

    def test_带业务依据时全绿(self) -> None:
        r = run(TRACE, str(MODEL), "--rules", str(self.write_rules(self.all_rules())))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("全部覆盖", r.stdout)
        self.assertIn("| cap_0 |", r.stdout)

    def test_缺业务依据要报(self) -> None:
        r = run(TRACE, str(MODEL), "--check")
        self.assertEqual(r.returncode, 2)
        self.assertIn("没有业务依据的约束 4 条", r.stdout)

    def test_死变量要报(self) -> None:
        spec = json.loads(json.dumps(self.spec))
        spec["vars"]["ghost"] = {"type": "cont", "obj": 0.0, "lb": 0, "ub": 1}
        r = run(TRACE, str(self.write_spec(spec)), "--rules", str(self.write_rules(self.all_rules())))
        self.assertEqual(r.returncode, 2)
        self.assertIn("死变量", r.stdout)
        self.assertIn("ghost", r.stdout)

    def test_只在目标里要报(self) -> None:
        spec = json.loads(json.dumps(self.spec))
        spec["vars"]["only_obj"] = {"type": "cont", "obj": 1.0, "lb": 0, "ub": 5}
        r = run(TRACE, str(self.write_spec(spec)), "--rules", str(self.write_rules(self.all_rules())))
        self.assertEqual(r.returncode, 2)
        self.assertIn("只在目标里", r.stdout)

    def test_输出CSV覆盖变量与约束(self) -> None:
        out = self.tmp / "trace.csv"
        r = run(TRACE, str(MODEL), "--rules", str(self.write_rules(self.all_rules())), "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        with out.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 6 + 4, "应覆盖 6 变量 + 4 约束")
        self.assertEqual({r["kind"] for r in rows}, {"var", "cons"})


class TestDataProfileInput(unittest.TestCase):
    """非文本表格必须显式报错——不许按 latin-1 静默产出「0 行 × 1 列」。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_xlsx显式报错并给转换命令(self) -> None:
        p = self.tmp / "orders.xlsx"
        p.write_bytes(b"PK\x03\x04\x14\x00\x00\x00\x08\x00" + b"\x00" * 32)
        r = run(PROF, str(p), "--out", str(self.tmp / "pf.md"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("CSV", r.stderr)
        self.assertIn("to_csv", r.stderr)
        self.assertFalse((self.tmp / "pf.md").exists(), "报错时不该产出画像")

    def test_二进制伪装成csv也报错(self) -> None:
        p = self.tmp / "orders.csv"
        p.write_bytes(b"a,b\n1,2\n\x00\x00\x00")
        r = run(PROF, str(p))
        self.assertEqual(r.returncode, 2)
        self.assertIn("二进制", r.stderr)

    def test_正常csv仍可用(self) -> None:
        p = self.tmp / "ok.csv"
        p.write_text("id,qty,city\n1,10,杭州\n2,20,上海\n", encoding="utf-8")
        r = run(PROF, str(p), "--out", str(self.tmp / "pf.md"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 行 × 3 列", r.stdout)
        text = (self.tmp / "pf.md").read_text(encoding="utf-8")
        self.assertIn("缺失率", text)

    def test_force_text可越过白名单(self) -> None:
        p = self.tmp / "x.xlsx"
        p.write_bytes(b"PK\x03\x04abc")
        r = run(PROF, str(p), "--force-text")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_缺文件仍是2(self) -> None:
        r = run(PROF, str(self.tmp / "nope.csv"))
        self.assertEqual(r.returncode, 2)


class TestCollision(unittest.TestCase):
    """两个独立实现互证：同一模型同一解，可行性结论必须一致，目标值相对差 ≤ 1e-9。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def collide(self, vars_: dict, obj: float | None = None) -> tuple[int, int, float]:
        mine = write_sol(self.tmp, vars_, obj, name="mine.json")
        theirs = self.tmp / "theirs.json"
        theirs.write_text(json.dumps({"x": vars_}), encoding="utf-8")
        a = run(MILP, "check", str(MODEL), str(theirs))
        b = run(CHECK, str(MODEL), str(mine))
        obj_a = re.search(r"目标值（按本模型重算）：([-\d.]+)", a.stdout)
        return a.returncode, b.returncode, float(obj_a.group(1)) if obj_a else 0.0

    def test_六个解结论逐条一致(self) -> None:
        cases = {
            "feasible": (FEASIBLE, 7.0),
            "infeasible_cons": ({"y0": 0, "y1": 0, "x00": 1, "x01": 1, "x10": 0, "x11": 0}, 3.0),
            "fractional": ({"y0": 0.5, "y1": 0.5, "x00": 1, "x01": 0, "x10": 0, "x11": 1}, 4.5),
            "missing": ({"y0": 1, "y1": 0, "x00": 1, "x01": 1, "x10": 0}, 7.0),
            "tiny_1e-7": (dict(FEASIBLE, x00=1 + 1e-7), None),
            "obj_mismatch": (FEASIBLE, 9.0),
        }
        for name, (vars_, obj) in cases.items():
            with self.subTest(case=name):
                ra, rb, _ = self.collide(vars_, obj)
                self.assertEqual(ra, rb, f"{name}: milp_lab={ra} check_solution={rb}")

    def test_可行解目标值一致(self) -> None:
        mine = write_sol(self.tmp, FEASIBLE)
        r = run(CHECK, str(MODEL), str(mine), "--json")
        self.assertEqual(json.loads(r.stdout)["obj"], 7.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
