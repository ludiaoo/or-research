"""零回归基线：把「未改动功能的输出与上一版逐字节相同」变成可复跑的测试。

做法：把一组只读命令的输出（路径 / 时间戳归一化后）存进 `tests/golden/`，
以后任何改动都必须让这些输出保持一模一样；动作类命令（init/ask）也包含在内。

有意改动输出时（比如修了一个错别字），用 `REGRESSION_UPDATE=1` 重新生成基线，
并在 CHANGELOG 里写明"输出变更"，否则这条测试会一直红。

运行：
    python -m unittest tests.test_regression -v
    REGRESSION_UPDATE=1 python -m unittest tests.test_regression      # 重生成基线
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY_PY = ROOT / "scripts" / "study.py"
CHECK_PY = ROOT / "scripts" / "check_solution.py"
GOOD = ROOT / "tests" / "fixtures" / "study_good"
GOLDEN = ROOT / "tests" / "golden"
UPDATE = os.environ.get("REGRESSION_UPDATE") == "1"


def _sub_path(text: str, p: Path | None, tag: str) -> str:
    """替换路径的三种写法：原样、JSON 转义（\\\\）、正斜杠。"""
    if p is None:
        return text
    s = str(p)
    for variant in (s.replace("\\", "\\\\"), s.replace("\\", "/"), s):
        text = text.replace(variant, tag)
    return text


def norm(text: str, study: Path | None, root: Path | None) -> str:
    """把路径与时间戳换掉，其余逐字节保留。"""
    text = _sub_path(text, study, "<STUDY>")
    text = _sub_path(text, root, "<ROOT>")
    text = _sub_path(text, STUDY_PY, "<STUDY_PY>")
    text = _sub_path(text, CHECK_PY, "<CHECK_PY>")
    text = _sub_path(text, ROOT, "<SKILL>")
    text = re.sub(r"\d{4}-\d{2}-\d{2}T[\d:.+:-]+", "<TS>", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "<TS>", text)
    return text.replace("\\", "/")


def run(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=120)


def golden_text(proc: subprocess.CompletedProcess, study: Path | None, root: Path | None) -> str:
    return (norm(proc.stdout, study, root) + "\n--- exit=" + str(proc.returncode) + "\n"
            + (norm(proc.stderr, study, root) if proc.stderr else ""))


class TestRegression(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.study = self.root / "g"
        r = run(STUDY_PY, "init", "g", "--root", str(self.root), "--idea", "回归基线")
        self.assertEqual(r.returncode, 0, r.stderr)
        for f in GOOD.glob("*.md"):
            shutil.copyfile(f, self.study / f.name)

    def compare(self, name: str, text: str) -> None:
        path = GOLDEN / f"{name}.txt"
        if UPDATE or not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            if UPDATE:
                return
        want = path.read_text(encoding="utf-8")
        if want != text:
            diff = [ln for ln in text.splitlines() if ln not in want.splitlines()][:6]
            self.fail(f"{name} 输出与基线不一致。前几处差异：\n  " + "\n  ".join(diff)
                      + "\n（若是有意改动，用 REGRESSION_UPDATE=1 重生成基线并写进 CHANGELOG）")

    def test_门状态机输出不变(self) -> None:
        cases = {
            "ask0": ("ask", "0", "--study", str(self.study)),
            "ask2": ("ask", "2", "--study", str(self.study)),
            "status": ("status", "--study", str(self.study)),
            "decisions": ("decisions", "--study", str(self.study)),
            "audit": ("audit", "--study", str(self.study)),
            "audit_json": ("audit", "--study", str(self.study), "--json"),
        }
        for name, args in cases.items():
            with self.subTest(case=name):
                self.compare(name, golden_text(run(STUDY_PY, *args), self.study, self.root))

    def test_跨门仍被拒(self) -> None:
        r = run(STUDY_PY, "pass", "7", "--force", "--note", "x", "--study", str(self.study))
        out = norm(r.stdout + r.stderr, self.study, self.root)
        self.assertEqual(r.returncode, 2, out)
        self.assertIn("reopen", out)

    def test_校验器输出不变(self) -> None:
        for name, sol in (("check_ok", "sol_feasible.json"),
                          ("check_bad", "sol_infeasible_cons.json")):
            with self.subTest(case=name):
                r = run(CHECK_PY, str(ROOT / "tests" / "fixtures" / "model_small.json"),
                        str(ROOT / "tests" / "fixtures" / sol))
                self.compare(name, golden_text(r, None, None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
