"""cuga_launch: retargeting the uvicorn command and putting src on PYTHONPATH, without starting CUGA."""
import os
import types
import unittest
from pathlib import Path

from harness_core import cuga_launch
from harness_core.cuga_launch import CUGA_TARGET, HARNESS_TARGET, patch_runner, retarget, with_src_on_path


class RetargetTest(unittest.TestCase):
    def test_the_demo_command_serves_the_harness_app(self):
        command = ["/py", "-m", "uvicorn", CUGA_TARGET, "--host", "0.0.0.0", "--port", "7860"]
        self.assertEqual(retarget(command), ["/py", "-m", "uvicorn", HARNESS_TARGET, "--host", "0.0.0.0", "--port", "7860"])

    def test_other_commands_are_unchanged(self):
        command = ["/py", "-m", "uvicorn", "cuga.backend.server.registry:app", "--port", "8001"]
        self.assertEqual(retarget(command), command)
        self.assertEqual(retarget([]), [])

    def test_the_input_is_not_modified(self):
        command = [CUGA_TARGET]
        retarget(command)
        self.assertEqual(command, [CUGA_TARGET])

    def test_targets_name_importable_modules(self):
        self.assertEqual(HARNESS_TARGET, "harness_core.cuga_server:app")


class PythonPathTest(unittest.TestCase):
    def test_src_is_prepended_once(self):
        env = {"PYTHONPATH": "/other"}
        with_src_on_path(env, Path("/proj/src"))
        with_src_on_path(env, Path("/proj/src"))
        self.assertEqual(env["PYTHONPATH"], os.pathsep.join(["/proj/src", "/other"]))

    def test_an_unset_or_empty_path_gets_only_src(self):
        for env in ({}, {"PYTHONPATH": ""}):
            with_src_on_path(env, Path("/proj/src"))
            self.assertEqual(env["PYTHONPATH"], "/proj/src")

    def test_the_default_src_dir_holds_harness_core(self):
        self.assertTrue((cuga_launch.SRC_DIR / "harness_core" / "cuga_server.py").is_file())


class PatchRunnerTest(unittest.TestCase):
    def test_the_wrapper_retargets_and_forwards_everything_else(self):
        calls = []

        def original(name, command, cwd=None, log_file=None, env_vars=None):
            calls.append((name, command, cwd, log_file, env_vars))
            return "proc"

        module = types.SimpleNamespace(run_direct_service=original)
        self.assertIs(patch_runner(module), original)
        result = module.run_direct_service("demo", ["py", CUGA_TARGET], None, env_vars={"A": "1"})
        self.assertEqual(result, "proc")
        self.assertEqual(calls, [("demo", ["py", HARNESS_TARGET], None, None, {"A": "1"})])

    def test_other_services_pass_through_untouched(self):
        calls = []
        module = types.SimpleNamespace(run_direct_service=lambda name, command, *a, **k: calls.append((name, command)))
        patch_runner(module)
        module.run_direct_service("registry", ["py", "-m", "uvicorn", "x:app"])
        self.assertEqual(calls, [("registry", ["py", "-m", "uvicorn", "x:app"])])


if __name__ == "__main__":
    unittest.main()
