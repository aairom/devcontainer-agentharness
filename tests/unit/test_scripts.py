"""scripts/use-profile.sh and scripts/smoke_llm.sh, run for real in a temporary copy of the project (offline)."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness_core.fake_llm import FakeLLM, text

ROOT = Path(__file__).resolve().parents[2]


class ScriptsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "src", self.root / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "scenarios", self.root / "scenarios", ignore=shutil.ignore_patterns("__pycache__", "tests"))
        shutil.copytree(ROOT / "scripts", self.root / "scripts")
        # smoke_llm.sh insists on .venv/bin/python; point it at the interpreter running this test.
        (self.root / ".venv" / "bin").mkdir(parents=True)
        (self.root / ".venv" / "bin" / "python").symlink_to(sys.executable)

    def tearDown(self):
        self.tmp.cleanup()

    def sh(self, *args, env_extra=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "WATSONX_", "HARNESS_", "MODEL_NAME"))}
        env.update(env_extra or {})
        return subprocess.run(
            ["bash", *args], check=False, cwd=self.root, env=env, capture_output=True, text=True, timeout=120
        )

    def test_scripts_in_repo_are_executable(self):
        for name in ("use-profile.sh", "smoke_llm.sh", "run-lab.sh"):
            mode = (ROOT / "scripts" / name).stat().st_mode
            self.assertTrue(mode & stat.S_IXUSR, f"scripts/{name} is not executable")

    def test_use_profile_requires_a_valid_argument(self):
        self.assertEqual(self.sh("scripts/use-profile.sh").returncode, 2)
        bad = self.sh("scripts/use-profile.sh", "cloud", "--no-smoke")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("not found", bad.stderr)
        self.assertFalse((self.root / ".env").exists())
        self.assertEqual(self.sh("scripts/use-profile.sh", "--bogus").returncode, 2)

    def test_list(self):
        out = self.sh("scripts/use-profile.sh", "--list")
        self.assertEqual(out.returncode, 0)
        for name in ("local", "hosted", "watsonx"):
            self.assertIn(name, out.stdout)

    def test_use_profile_writes_env_and_active_profile(self):
        out = self.sh("scripts/use-profile.sh", "hosted", "--no-smoke")
        self.assertEqual(out.returncode, 0, out.stderr)
        env = (self.root / ".env").read_text()
        self.assertIn("HARNESS_PROFILE=hosted", env)
        self.assertNotIn("generate-with-openssl", env)
        self.assertEqual((self.root / ".active-profile").read_text().strip(), "hosted")

    def test_smoke_reports_placeholder_and_exits_nonzero(self):
        self.sh("scripts/use-profile.sh", "local", "--no-smoke")
        out = self.sh("scripts/smoke_llm.sh")
        self.assertEqual(out.returncode, 1)
        self.assertIn("MODEL_NAME", out.stdout)

    def test_smoke_passes_against_fake_llm_and_use_profile_runs_it(self):
        with FakeLLM([text("ready")], models=["fake-model"]) as fake:
            self.sh("scripts/use-profile.sh", "local", "--no-smoke")
            env_path = self.root / ".env"
            lines = []
            for line in env_path.read_text().splitlines():
                if line.startswith(("OPENAI_BASE_URL=", "LLM_BASE_URL=")):
                    line = f"{line.split('=')[0]}={fake.base_url}"
                elif line.startswith("MODEL_NAME="):
                    line = "MODEL_NAME=fake-model"
                lines.append(line)
            env_path.write_text("\n".join(lines) + "\n")

            out = self.sh("scripts/smoke_llm.sh")
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertIn("smoke test passed", out.stdout)

            again = self.sh("scripts/use-profile.sh", "local")  # same profile: values kept, smoke runs
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("smoke test passed", again.stdout)

    def test_smoke_without_venv_explains_itself(self):
        (self.root / ".venv" / "bin" / "python").unlink()
        out = self.sh("scripts/smoke_llm.sh")
        self.assertEqual(out.returncode, 2)
        self.assertIn("uv sync", out.stderr)

    def test_failed_smoke_does_not_fail_use_profile(self):
        out = self.sh("scripts/use-profile.sh", "local")  # placeholders: smoke fails, profile still set
        self.assertEqual(out.returncode, 0)
        self.assertIn("Smoke test failed", out.stderr)
        self.assertEqual((self.root / ".active-profile").read_text().strip(), "local")


class RunLabScriptTest(unittest.TestCase):
    """scripts/run-lab.sh resolves a lab by number or folder name and runs its lab.py with the project on the path."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "scripts").mkdir()
        shutil.copy(ROOT / "scripts" / "run-lab.sh", self.root / "scripts" / "run-lab.sh")
        (self.root / ".venv" / "bin").mkdir(parents=True)
        (self.root / ".venv" / "bin" / "python").symlink_to(sys.executable)
        lab = self.root / "labs" / "01-demo"
        lab.mkdir(parents=True)
        (lab / "lab.py").write_text("import sys\nprint('ran', sys.argv[1:])\n")
        (self.root / "labs" / "02-nolab").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def sh(self, *args):
        return subprocess.run(
            ["bash", "scripts/run-lab.sh", *args], check=False, cwd=self.root, capture_output=True, text=True, timeout=60
        )

    def test_runs_by_number_and_passes_arguments(self):
        for ref in ("1", "01", "01-demo"):
            result = self.sh(ref, "--deny")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("ran ['--deny']", result.stdout)

    def test_unknown_or_missing_lab_is_an_error(self):
        for ref in ("9", "02", "nope"):
            result = self.sh(ref)
            self.assertEqual(result.returncode, 2)
            self.assertIn("no runnable lab", result.stderr)

    def test_usage_without_arguments(self):
        result = self.sh()
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


if __name__ == "__main__":
    unittest.main()
