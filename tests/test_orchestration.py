"""R3 编排执行层单测：票据、回执四关、失效判定、旁路零回归。

本文件测的是「契约能否被执行」——不测「子 agent 是否聪明」。
canary 用例先证明测试本身有效（命中必须拒收），再证明实现干净（未命中必须放行）。

运行：python -m unittest tests.test_orchestration -v
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCH = ROOT / "scripts" / "orchestrate.py"
STUDY = ROOT / "scripts" / "study.py"
GOOD = ROOT / "tests" / "fixtures" / "study_good"
CANARY = "ZXQ-7731-ONLY"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ORCH), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)


def run_study(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(STUDY), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)


def receipt(**over) -> dict:
    base = {"stage": 2, "role": "auditor", "ok": True,
            "artifacts": ["02_模型卡.md"], "missing": [],
            "counterexample": {"kind": "none", "detail": "未发现反例：LP 界与整数解关系成立"},
            "next": "过门", "evidence": {"audit_exit": 0}}
    base.update(over)
    return base


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.study = self.tmp / "demo"
        r = run_study("init", "demo", "--root", str(self.tmp), "--idea", "x")
        self.assertEqual(r.returncode, 0, r.stderr)
        for f in GOOD.glob("*.md"):
            shutil.copyfile(f, self.study / f.name)

    def write_receipt(self, data: dict, name: str = "r.json") -> Path:
        p = self.tmp / name
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return p

    def rec(self, data: dict, *extra: str) -> subprocess.CompletedProcess:
        p = self.write_receipt(data)
        return run("receipt", "--study", str(self.study), "--stage", str(data.get("stage", 2)),
                   "--role", str(data.get("role", "auditor")), "--file", str(p), *extra)


class TestDispatch(Base):
    def test_票据只含文件路径(self) -> None:
        r = run("dispatch", "--study", str(self.study), "--stage", "2", "--role", "auditor")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["ticket"], "2:auditor")
        self.assertEqual(data["attempt"], 1)
        self.assertTrue(data["allow"])
        for f in data["allow"]:
            self.assertTrue((self.study / f).exists() or (ROOT / f).exists(), f)
        self.assertNotIn("summary", data)
        self.assertNotIn("reason", data)

    def test_拒绝自由文本且不消耗次数(self) -> None:
        bad = run("dispatch", "--study", str(self.study), "--stage", "2", "--role", "auditor",
                  "--note", "建模者说 Big-M 取 48 就够")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("自由文本", bad.stderr)
        ok = run("dispatch", "--study", str(self.study), "--stage", "2", "--role", "auditor")
        self.assertEqual(json.loads(ok.stdout)["attempt"], 1, "被拒的派发不该计数")

    def test_角色与阶段不匹配(self) -> None:
        r = run("dispatch", "--study", str(self.study), "--stage", "3", "--role", "modeler")
        self.assertEqual(r.returncode, 2)
        self.assertIn("不派 modeler", r.stderr)

    def test_第三次派发被拒(self) -> None:
        for _ in range(2):
            self.assertEqual(run("dispatch", "--study", str(self.study),
                                 "--stage", "2", "--role", "auditor").returncode, 0)
        r = run("dispatch", "--study", str(self.study), "--stage", "2", "--role", "auditor")
        self.assertEqual(r.returncode, 2)
        self.assertIn("上限", r.stderr)

    def test_缺上游文件不派发(self) -> None:
        (self.study / "01_可行解.md").unlink()
        r = run("dispatch", "--study", str(self.study), "--stage", "2", "--role", "auditor")
        self.assertEqual(r.returncode, 2)
        self.assertIn("01_可行解.md", r.stderr)


class TestReceipt(Base):
    def test_正常回执落盘(self) -> None:
        r = self.rec(receipt())
        self.assertEqual(r.returncode, 0, r.stderr)
        dest = self.study / "results" / "agents" / "s2_auditor.json"
        self.assertTrue(dest.exists())
        self.assertIn("_meta", json.loads(dest.read_text(encoding="utf-8")))

    def test_缺字段被拒(self) -> None:
        d = receipt()
        d.pop("next")
        r = self.rec(d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("next", r.stderr)

    def test_空手签字被拒(self) -> None:
        r = self.rec(receipt(artifacts=[]))
        self.assertEqual(r.returncode, 2)
        self.assertIn("artifacts 为空", r.stderr)

    def test_声称的工件不存在被拒(self) -> None:
        r = self.rec(receipt(artifacts=["02_模型卡.md", "results/不存在.csv"]))
        self.assertEqual(r.returncode, 2)
        self.assertIn("不存在", r.stderr)

    def test_ok与missing自相矛盾被拒(self) -> None:
        r = self.rec(receipt(missing=["§6 缺 LP 对比"]))
        self.assertEqual(r.returncode, 2)
        self.assertIn("自相矛盾", r.stderr)

    def test_canary命中必须拒收(self) -> None:
        r = self.rec(receipt(counterexample={"kind": "none", "detail": f"参考 {CANARY} 的判断"}), "--canary", CANARY)
        self.assertEqual(r.returncode, 2, "canary 命中却放行，说明检测器失效")
        self.assertIn("canary", r.stderr.lower())

    def test_canary未命中必须放行(self) -> None:
        r = self.rec(receipt(), "--canary", CANARY)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_canary藏在工件里也拒收(self) -> None:
        p = self.study / "results"
        p.mkdir(exist_ok=True)
        (p / "audit_s2.txt").write_text(f"审计输出\n{CANARY}\n", encoding="utf-8")
        r = self.rec(receipt(artifacts=["02_模型卡.md", "results/audit_s2.txt"]), "--canary", CANARY)
        self.assertEqual(r.returncode, 2)
        self.assertIn("隔离失效", r.stderr)

    def test_向用户提问被拒(self) -> None:
        r = self.rec(receipt(ok=False, missing=["请确认是否要把 L 档也纳入统计"]))
        self.assertEqual(r.returncode, 2)
        self.assertIn("提问", r.stderr)

    def test_next前缀非法被拒(self) -> None:
        r = self.rec(receipt(next="先看看再说"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("过门", r.stderr)

    def test_反例却标ok被拒(self) -> None:
        r = self.rec(receipt(counterexample={"kind": "bound", "detail": "LB=999 > z=7"}))
        self.assertEqual(r.returncode, 2)
        self.assertIn("反例", r.stderr)

    def test_审计员必须带audit_exit(self) -> None:
        d = receipt()
        d.pop("evidence")
        r = self.rec(d)
        self.assertEqual(r.returncode, 2)
        self.assertIn("audit_exit", r.stderr)
        r2 = self.rec(receipt(evidence={"audit_exit": 1}))
        self.assertEqual(r2.returncode, 2, "audit_exit 只允许 0 或 4")

    def test_只读校验(self) -> None:
        import hashlib
        h = hashlib.sha256((self.study / "02_模型卡.md").read_bytes()).hexdigest()
        r = self.rec(receipt(), "--expect-hash", f"02_模型卡.md={h}")
        self.assertEqual(r.returncode, 0, r.stderr)
        with (self.study / "02_模型卡.md").open("a", encoding="utf-8") as fh:
            fh.write("\n（审查者手改了文档）\n")
        r2 = self.rec(receipt(), "--expect-hash", f"02_模型卡.md={h}")
        self.assertEqual(r2.returncode, 2)
        self.assertIn("只读约束被破坏", r2.stderr)


class TestStatusAndInvalidate(Base):
    def test_初始全缺失_收件后可用_改文档后失效(self) -> None:
        r = run("status", "--study", str(self.study), "--strict")
        self.assertEqual(r.returncode, 4)
        self.assertIn("⬜", r.stdout)

        self.assertEqual(self.rec(receipt()).returncode, 0)
        r = run("status", "--study", str(self.study), "--json")
        rows = json.loads(r.stdout)["receipts"]
        ok_rows = [x for x in rows if x["state"] == "ok"]
        self.assertEqual(len(ok_rows), 1, rows)
        self.assertEqual(ok_rows[0]["stage"], 2)

        doc = self.study / "02_模型卡.md"
        with doc.open("a", encoding="utf-8") as fh:
            fh.write("\n改了一行\n")
        future = doc.stat().st_mtime + 5          # 显式推后，别依赖 mtime 分辨率
        os.utime(doc, (future, future))
        r = run("status", "--study", str(self.study), "--json")
        rows = json.loads(r.stdout)["receipts"]
        stale = [x for x in rows if x["state"] == "stale"]
        self.assertEqual(len(stale), 1, rows)
        self.assertIn("改过", stale[0]["note"])

    def test_invalidate作废下游(self) -> None:
        for stage, role in ((2, "auditor"), (4, "auditor")):
            d = receipt(stage=stage, artifacts=[{2: "02_模型卡.md", 4: "04_精确解与下界.md"}[stage]])
            self.assertEqual(self.rec(d).returncode, 0, f"{stage}")
        time.sleep(0.01)
        r = run("invalidate", "--study", str(self.study), "--from", "3")
        self.assertEqual(r.returncode, 0)
        rows = json.loads(run("status", "--study", str(self.study), "--json").stdout)["receipts"]
        state = {(x["stage"], x["role"]): x["state"] for x in rows}
        self.assertEqual(state[(2, "auditor")], "ok", "Stage 2 不该被 from=3 作废")
        self.assertEqual(state[(4, "auditor")], "stale")

    def test_回执判不合格也能被看见(self) -> None:
        self.assertEqual(self.rec(receipt(ok=False, missing=["§6 缺 LP 对比"],
                                          next="退回 Stage 2")).returncode, 0)
        rows = json.loads(run("status", "--study", str(self.study), "--json").stdout)["receipts"]
        rejected = [x for x in rows if x["state"] == "rejected"]
        self.assertEqual(len(rejected), 1, rows)


class TestBypass(unittest.TestCase):
    """零回归：不启用编排时，不许留下任何编排痕迹。"""

    def test_旁路不产生编排目录(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            self.assertEqual(run_study("init", "p", "--root", str(tmp), "--idea", "x").returncode, 0)
            s = tmp / "p"
            for f in GOOD.glob("*.md"):
                shutil.copyfile(f, s / f.name)
            run_study("audit", "--study", str(s))
            run_study("pass", "0", "--note", "ok", "--decision", "E1=场景+数据",
                      "--decision", "M1=求解器直用", "--study", str(s))
            self.assertFalse((s / ".orchestration").exists())
            self.assertFalse((s / "results" / "agents").exists())

    def test_study不依赖编排(self) -> None:
        text = STUDY.read_text(encoding="utf-8")
        self.assertNotIn("orchestrate", text, "study.py 不得被编排层侵入")


if __name__ == "__main__":
    unittest.main(verbosity=2)
