"""Import-direction contract (plan section 3), checked on the AST so nothing needs to be imported.

- labs/* and scenarios/* may only import harness_core (plus stdlib and third-party), never each other.
- harness_core never imports labs or scenarios statically (it loads providers via importlib by name).
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT_PACKAGES = {"labs", "scenarios", "harness_core"}


def imported_roots(path: Path) -> set[str]:
    """Top-level module names imported by ``path``; relative imports count as the file's own package."""
    roots = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            roots.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def py_files(folder: str) -> list[Path]:
    base = ROOT / folder
    return [p for p in base.rglob("*.py") if ".venv" not in p.parts and "__pycache__" not in p.parts]


class ImportDirectionTest(unittest.TestCase):
    def test_helper_detects_imports(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.py"
            f.write_text("import os\nfrom labs.a import b\nfrom . import c\nimport scenarios.local\n")
            self.assertEqual(imported_roots(f), {"os", "labs", "scenarios"})

    def test_core_does_not_import_labs_or_scenarios(self):
        for f in py_files("src/harness_core"):
            bad = imported_roots(f) & {"labs", "scenarios"}
            self.assertFalse(bad, f"{f.relative_to(ROOT)} imports {bad}")

    def test_scenarios_import_only_core_from_the_project(self):
        for f in py_files("scenarios"):
            own = "scenarios"
            bad = (imported_roots(f) & PROJECT_PACKAGES) - {"harness_core", own}
            self.assertFalse(bad, f"{f.relative_to(ROOT)} imports {bad}")
            # a scenario must not import a sibling scenario
            parts = f.relative_to(ROOT).parts
            if len(parts) > 2:
                text = f.read_text(encoding="utf-8")
                for other in {"local", "hosted", "watsonx"} - {parts[1]}:
                    self.assertNotIn(f"scenarios.{other}", text, f"{f.relative_to(ROOT)} reaches into scenarios.{other}")

    def test_labs_import_only_core_from_the_project(self):
        for f in py_files("labs"):
            bad = imported_roots(f) & {"scenarios", "labs"}
            self.assertFalse(bad, f"{f.relative_to(ROOT)} imports {bad}")


if __name__ == "__main__":
    unittest.main()
