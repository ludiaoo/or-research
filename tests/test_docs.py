"""文档守卫：防止 SKILL.md / README.md 退化（体积、首屏、引用完整性、版本一致）。

这组测试是冲着"另一份 skill 的 13 个引用指向不存在的文件"这个问题写的：
文档可以长可以短，但不许承诺了不存在的文件，也不许把入口埋到第二屏。

运行：python -m unittest tests.test_docs -v
"""
from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"
README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
REFS = ROOT / "references"
VERSION = "1.4.0"

# 这些路径在运行时才存在（`init` 生成的研究目录内），不是仓库文件
RUNTIME = {
    "00_问题界定.md", "01_可行解.md", "02_模型卡.md", "03_算例与基线.md",
    "04_精确解与下界.md", "05_算法设计.md", "06_计算实验.md", "07_交付与结论.md",
    "state.json", "复现清单.md", "data/profile.md", "data/raw/_profile.md",
    "results/agents/sN_auditor.json",
}
# 外部仓库里的文件，允许在文档里被提到，但必须带上下文说明
EXTERNAL = {"export_web.py"}


def exists(rel: str) -> bool:
    if rel in RUNTIME or rel in EXTERNAL:
        return True
    for d in ("", "scripts", "references", "amap/scripts", "amap/assets", "amap/references",
              "tests", "tests/fixtures", "templates", "agents", "examples",
              "scripts/algotemplates"):
        if (ROOT / d / rel).exists():
            return True
    return False


def refs_in(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    got = re.findall(r"`([\w./\u4e00-\u9fa5-]+\.(?:md|py|json|html|png|txt))`", text)
    return sorted(set(got))


class TestReferences(unittest.TestCase):
    def test_description不超过1024字符(self) -> None:
        """平台常见上限 1024；超了尾部的地图类触发词会被截断。"""
        m = re.search(r"description: \|\n(.*?)\n(?=\w[\w-]*:)", SKILL.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(m, "frontmatter 里找不到 description")
        n = len(m.group(1))
        self.assertLessEqual(n, 1024, f"description {n} 字符，超过 1024 上限")
        self.assertGreaterEqual(n, 600, f"description 只有 {n} 字符，触发词可能被删太多")

    def test_description保留关键触发词(self) -> None:
        m = re.search(r"description: \|\n(.*?)\n(?=\w[\w-]*:)", SKILL.read_text(encoding="utf-8"), re.S)
        desc = m.group(1)
        for kw in ("求解器直用", "amap", "无人机", "灵敏度", "复算", "不适用"):
            self.assertIn(kw, desc, f"description 丢了关键触发词「{kw}」")

    def test_端到端示例齐备(self) -> None:
        """示例是「5 分钟判断值不值得用」的唯一入口，缺件就等于没有。"""
        e2e = ROOT / "examples" / "e2e"
        for f in ("run_demo.py", "model_weak.json", "model_strong.json",
                  "solution.json", "rules.csv", "data/orders.csv"):
            self.assertTrue((e2e / f).exists(), f"端到端示例缺 {f}")
        docs = sorted(x.name for x in (e2e / "docs").glob("0*.md"))
        self.assertEqual(len(docs), 8, f"示例阶段文档应 8 份，实为 {len(docs)}：{docs}")

    def test_端到端示例真能跑通(self) -> None:
        """跑一遍 run_demo.py：8 道门 + 33 条断言 + 全部工件，任何一步失败即红。"""
        r = subprocess.run([sys.executable, str(ROOT / "examples" / "e2e" / "run_demo.py")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("端到端跑通", r.stdout)
        self.assertIn("8 道门全部确认", r.stdout)

    def test_引用的文件都存在(self) -> None:
        for doc in (SKILL, README):
            miss = [r for r in refs_in(doc) if not exists(r)]
            self.assertEqual(miss, [], f"{doc.name} 引用了不存在的文件：{miss}")

    def test_参考文档数与目录一致(self) -> None:
        files = sorted(p.name for p in REFS.glob("*.md"))
        self.assertEqual(len(files), 22, files)

    def test_资源索引覆盖全部参考文档(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        missing = [f for f in sorted(p.name for p in REFS.glob("*.md")) if f not in text]
        self.assertEqual(missing, [], f"这些参考文档没进资源索引：{missing}")


class TestShape(unittest.TestCase):
    def test_首屏就有入口(self) -> None:
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("## 30 秒上手", text)
        entry = text.index("## 30 秒上手")
        self.assertLess(entry, text.index("## 定位"), "上手必须排在「定位」之前")
        self.assertLess(entry, 2000, "上手不该埋到 2000 字符之后")

    def test_体积上限(self) -> None:
        size = len(SKILL.read_bytes())
        self.assertLessEqual(size, 42000, f"SKILL.md 已 {size} 字节，超过 42 KB 上限；"
                                          "新增内容请进 references/")

    def test_红线没丢(self) -> None:
        full = (REFS / "硬红线.md").read_text(encoding="utf-8")
        nums = re.findall(r"^(\d+)\. \*\*", full, re.M)
        self.assertEqual(len(nums), 35, f"硬红线应为 35 条，实为 {len(nums)}")
        self.assertEqual([int(n) for n in nums], list(range(1, 36)), "编号必须连续")

        body = SKILL.read_text(encoding="utf-8").split("## 硬红线", 1)[1].split("\n## ", 1)[0]
        self.assertLessEqual(len(re.findall(r"^\d+\. ", body, re.M)), 8,
                             "正文红线不宜超过 8 条（其余在 references/硬红线.md）")

    def test_元数据齐全(self) -> None:
        fm = SKILL.read_text(encoding="utf-8").split("---")[1]
        for key in ("name:", "description:", "version:", "allowed-tools:", "argument-hint:"):
            self.assertIn(key, fm, f"frontmatter 缺 {key}")


class TestVersion(unittest.TestCase):
    def test_三处版本号一致(self) -> None:
        fm = SKILL.read_text(encoding="utf-8").split("---")[1]
        m = re.search(r"^version:\s*(\S+)", fm, re.M)
        self.assertIsNotNone(m, "frontmatter 缺 version")
        self.assertEqual(m.group(1), VERSION)

        plain = re.sub(r"[*`]", "", README.read_text(encoding="utf-8"))
        self.assertIn(f"当前版本 v{VERSION}", plain, "README 里没写当前版本")
        self.assertIn(f"v{VERSION}", CHANGELOG.read_text(encoding="utf-8"),
                      "CHANGELOG 里没有当前版本")


class TestEnvCheck(unittest.TestCase):
    def test_自检可跑且必需项齐(self) -> None:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "env_check.py")],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("必需项齐全", r.stdout)

    def test_json可解析(self) -> None:
        import json
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "env_check.py"), "--json"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
        data = json.loads(r.stdout)
        self.assertIn("ok", data)
        self.assertTrue(any(c["name"] == "Python" for c in data["checks"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
