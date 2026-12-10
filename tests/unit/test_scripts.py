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
        for name in ("use-profile.sh", "smoke_llm.sh", "run-lab.sh", "live-matrix.sh"):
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

            # The fake server listens on 127.0.0.1, which the project refuses inside a container.
            out = self.sh("scripts/smoke_llm.sh", env_extra={"HARNESS_ASSUME_HOST": "1"})
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertIn("smoke test passed", out.stdout)

            again = self.sh("scripts/use-profile.sh", "local", env_extra={"HARNESS_ASSUME_HOST": "1"})  # same profile: values kept, smoke runs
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
        scenario = self.root / "labs" / "scenario-labs" / "A1-demo"
        scenario.mkdir(parents=True)
        (scenario / "lab.py").write_text("print('scenario ran')\n")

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

    def test_runs_a_scenario_lab_by_code_or_path(self):
        for ref in ("A1", "a1", "scenario-labs/A1-demo", "labs/scenario-labs/A1-demo"):
            result = self.sh(ref)
            self.assertEqual(result.returncode, 0, f"{ref}: {result.stderr}")
            self.assertIn("scenario ran", result.stdout)

    def test_unknown_or_missing_lab_is_an_error(self):
        for ref in ("9", "02", "nope", "B1", "C9"):
            result = self.sh(ref)
            self.assertEqual(result.returncode, 2)
            self.assertIn("no runnable lab", result.stderr)

    def test_usage_without_arguments(self):
        result = self.sh()
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


class LiveMatrixScriptTest(unittest.TestCase):
    """scripts/live-matrix.sh picks the live targets for the active profile (checked with --dry-run: no model needed)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "scripts").mkdir()
        shutil.copy(ROOT / "scripts" / "live-matrix.sh", self.root / "scripts" / "live-matrix.sh")

    def tearDown(self):
        self.tmp.cleanup()

    def sh(self, *args, profile=None):
        if profile is not None:
            (self.root / ".env").write_text(f"HARNESS_PROFILE={profile}\n")
        return subprocess.run(
            ["bash", "scripts/live-matrix.sh", *args], check=False, cwd=self.root, capture_output=True, text=True, timeout=60
        )

    def test_each_profile_gets_its_own_scenario_lab(self):
        for profile, lab in (("local", "A1-airgap-drill"), ("hosted", "B1-cost-lens"), ("watsonx", "C1-governed-agent")):
            result = self.sh("--dry-run", profile=profile)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(lab, result.stdout)
            self.assertIn("labs/01-hello-agent", result.stdout)
            self.assertNotIn("04-supervisor", result.stdout)

    def test_all_adds_the_heavier_labs(self):
        result = self.sh("--dry-run", "--all", profile="local")
        self.assertIn("04-supervisor", result.stdout)
        self.assertIn("06-stretch-knowledge", result.stdout)

    def test_missing_profile_and_bad_argument_are_errors(self):
        result = self.sh("--dry-run")
        self.assertEqual(result.returncode, 2)
        self.assertIn("use-profile.sh", result.stderr)
        result = self.sh("--bogus", profile="local")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)

    def test_without_venv_it_explains_itself(self):
        result = self.sh(profile="local")
        self.assertEqual(result.returncode, 2)
        self.assertIn(".venv is missing", result.stderr)


class StartScriptPersistenceTest(unittest.TestCase):
    """scripts/start.sh must hand the app a persistent settings store (ADR 65); the app is replaced by a probe."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(ROOT / "scripts", self.root / "scripts")

    def tearDown(self):
        subprocess.run(["bash", "scripts/stop.sh"], cwd=self.root, capture_output=True, timeout=30, check=False)
        self.tmp.cleanup()

    def start(self, env_file=""):
        seen = self.root / "seen.txt"
        (self.root / ".env").write_text(
            f"APP_START_CMD=\"env | grep -E '^(CUGA_|DYNACONF_)' > {seen}; sleep 5\"\nAPP_PORT=7899\n{env_file}"
        )
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CUGA_", "DYNACONF_"))}
        result = subprocess.run(
            ["bash", "scripts/start.sh"], cwd=self.root, env=clean, capture_output=True, text=True, timeout=60, check=False
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for _ in range(20):
            if seen.exists() and seen.read_text():
                break
            subprocess.run(["sleep", "0.25"], check=False)
        return dict(line.split("=", 1) for line in seen.read_text().splitlines())

    def test_defaults_keep_settings_outside_venv_and_reload_them(self):
        seen = self.start()
        self.assertEqual(Path(seen["CUGA_DBS_DIR"]).resolve(), (self.root / ".cuga" / "dbs").resolve())
        self.assertTrue((self.root / ".cuga" / "dbs").is_dir())
        self.assertNotIn(".venv", seen["CUGA_DBS_DIR"])
        self.assertEqual(seen["DYNACONF_STORAGE__PRESERVE_CONFIGS_ON_STARTUP"], "local")
        self.assertEqual(seen["DYNACONF_KNOWLEDGE__ENABLED"], "true")

    def test_env_file_overrides_every_default(self):
        custom = self.root / "elsewhere"
        seen = self.start(
            f"CUGA_DBS_DIR={custom}\nDYNACONF_STORAGE__PRESERVE_CONFIGS_ON_STARTUP=prod\nDYNACONF_KNOWLEDGE__ENABLED=false\n"
        )
        self.assertEqual(seen["CUGA_DBS_DIR"], str(custom))
        self.assertEqual(seen["DYNACONF_STORAGE__PRESERVE_CONFIGS_ON_STARTUP"], "prod")
        self.assertEqual(seen["DYNACONF_KNOWLEDGE__ENABLED"], "false")
        self.assertTrue(custom.is_dir())


class StopScriptTest(unittest.TestCase):
    """scripts/stop.sh must end every server of THIS project, including orphans, and nothing else.

    The real app is replaced by a fake ``.venv/bin/python`` (a bash script) whose command line looks like
    ``python -m uvicorn cuga.backend...`` and which spawns a detached child, like ``cuga start demo`` does.
    """

    FAKE = (
        "#!/usr/bin/env bash\n"
        'if [ -z "${FAKE_CHILD:-}" ]; then FAKE_CHILD=1 "$0" "$@" & fi\n'
        "while true; do sleep 1; done\n"
    )

    APP_ARGS = "-m uvicorn cuga.backend.server.main:app"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        shutil.copytree(ROOT / "scripts", self.root / "scripts")
        (self.root / ".venv" / "bin").mkdir(parents=True)
        fake = self.root / ".venv" / "bin" / "python"
        fake.write_text(self.FAKE)
        fake.chmod(0o755)
        (self.root / ".env").write_text(f'APP_START_CMD="{fake} {self.APP_ARGS}"\nAPP_PORT=7898\n')
        self.bystanders = []

    def tearDown(self):
        for proc in self.bystanders:
            proc.kill()
        self.stop()
        self.tmp.cleanup()

    def sh(self, name):
        return subprocess.run(
            ["bash", f"scripts/{name}"], cwd=self.root, capture_output=True, text=True, timeout=60, check=False
        )

    def stop(self):
        return self.sh("stop.sh")

    def servers(self):
        """Pids of processes whose command line points into this test project's .venv."""
        out = subprocess.run(["ps", "-Ao", "pid=,command="], capture_output=True, text=True, check=True).stdout
        return [int(line.split(None, 1)[0]) for line in out.splitlines() if f"{self.root}/.venv/bin/" in line]

    def start(self):
        result = self.sh("start.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        for _ in range(40):  # the launcher and its child
            if len(self.servers()) >= 2:
                return
            subprocess.run(["sleep", "0.1"], check=False)
        self.fail(f"fake app did not come up: {self.servers()}")

    def test_stop_ends_launcher_and_children_on_first_attempt(self):
        self.start()
        result = self.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Application stopped", result.stdout)
        self.assertEqual(self.servers(), [])
        self.assertFalse((self.root / ".run" / "app.pid").exists())

    def test_stop_reaches_orphans_when_the_launcher_is_already_dead(self):
        """The reported bug: 'Not running (stale pid ...)' while the real servers kept running."""
        self.start()
        pid = int((self.root / ".run" / "app.pid").read_text())
        subprocess.run(["kill", "-9", str(pid)], check=True)
        for _ in range(20):
            if pid not in self.servers():
                break
            subprocess.run(["sleep", "0.1"], check=False)
        self.assertTrue(self.servers(), "test setup: expected surviving orphans")
        result = self.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("stale pid", result.stdout)
        self.assertEqual(self.servers(), [])

    def test_stop_works_without_a_pid_file(self):
        self.start()
        (self.root / ".run" / "app.pid").unlink()
        self.assertEqual(self.stop().returncode, 0)
        self.assertEqual(self.servers(), [])

    def test_stop_is_idempotent_and_quiet_when_nothing_runs(self):
        first, second = self.stop(), self.stop()
        self.assertEqual((first.returncode, second.returncode), (0, 0))
        self.assertIn("Not running", second.stdout)

    def test_a_recycled_pid_in_a_stale_pid_file_is_never_killed(self):
        bystander = subprocess.Popen(["sleep", "300"], cwd=self.root)
        self.bystanders.append(bystander)
        run = self.root / ".run"
        run.mkdir()
        (run / "app.pid").write_text(str(bystander.pid))
        os.utime(run / "app.pid", (1_700_000_000, 1_700_000_000))  # file older than the process
        result = self.stop()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(bystander.poll(), "stop.sh killed an unrelated process")

    def test_servers_of_another_project_are_left_alone(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        other_root = Path(other.name).resolve()
        (other_root / ".venv" / "bin").mkdir(parents=True)
        fake = other_root / ".venv" / "bin" / "python"
        fake.write_text(self.FAKE)
        fake.chmod(0o755)
        proc = subprocess.Popen([str(fake), "-m", "uvicorn", "cuga.backend.server.main:app"], cwd=other_root)
        self.bystanders.append(proc)
        self.start()
        self.assertEqual(self.stop().returncode, 0)
        self.assertEqual(self.servers(), [])
        self.assertIsNone(proc.poll(), "stop.sh killed a server that belongs to another project")

    def test_stop_script_is_executable(self):
        self.assertTrue((ROOT / "scripts" / "stop.sh").stat().st_mode & stat.S_IXUSR)


class StopSelectorWrapperTest(StopScriptTest):
    """The same guarantees when the app is served through the LLM selector wrapper (harness_core.cuga_server)."""

    APP_ARGS = "-m uvicorn harness_core.cuga_server:app"


class StopLauncherTest(StopScriptTest):
    """...and when only the selector launcher (harness_core.cuga_launch) is on the command line."""

    APP_ARGS = "-m harness_core.cuga_launch start demo"


if __name__ == "__main__":
    unittest.main()
