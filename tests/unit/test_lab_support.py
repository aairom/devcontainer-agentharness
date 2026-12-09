"""lab_support: pure helpers offline, plus the approval pause/resume protocol against the real CUGA SDK."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from harness_core import demo_tools, lab_support
from harness_core.config import load_settings
from harness_core.cuga_factory import build_agent
from harness_core.fake_llm import FakeLLM, text, tool_call

FLAG = "DYNACONF_ADVANCED_FEATURES__RUN_RECEIPT"


class FeatureFlagsTest(unittest.TestCase):
    def test_sets_and_restores_env_when_unset(self):
        os.environ.pop(FLAG, None)
        with lab_support.feature_flags(run_receipt=True):
            self.assertEqual(os.environ[FLAG], "true")
        self.assertNotIn(FLAG, os.environ)

    def test_restores_previous_env_value(self):
        os.environ[FLAG] = "false"
        try:
            with lab_support.feature_flags(run_receipt=True):
                self.assertEqual(os.environ[FLAG], "true")
            self.assertEqual(os.environ[FLAG], "false")
        finally:
            os.environ.pop(FLAG, None)

    def test_restores_on_error(self):
        os.environ.pop(FLAG, None)
        with self.assertRaises(RuntimeError), lab_support.feature_flags(run_receipt=True):
            raise RuntimeError("boom")
        self.assertNotIn(FLAG, os.environ)

    def test_updates_and_restores_the_live_setting(self):
        from cuga.config import settings  # importing it here makes the "already imported" branch run

        before = settings.advanced_features.run_receipt
        with lab_support.feature_flags(run_receipt=not before):
            self.assertEqual(settings.advanced_features.run_receipt, not before)
        self.assertEqual(settings.advanced_features.run_receipt, before)


class TrajectoryTest(unittest.TestCase):
    def _write(self, folder: Path, name: str, steps: list[dict]) -> Path:
        path = folder / name
        path.write_text(json.dumps({"steps": steps}), encoding="utf-8")
        return path

    def test_find_skips_bookkeeping_and_hidden_files(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            self.assertIsNone(lab_support.find_trajectory_file(folder))
            for name in ("results.json", "metadata.json", ".json"):
                (folder / name).write_text("{}")
            self.assertIsNone(lab_support.find_trajectory_file(folder))
            wanted = self._write(folder, "abc123.json", [])
            self.assertEqual(lab_support.find_trajectory_file(folder), wanted)

    def test_summarize_and_format(self):
        with tempfile.TemporaryDirectory() as d:
            path = self._write(Path(d), "run.json", [
                {"name": "Assistant_tool_calls", "data": "get_account_revenue\n  Acme", "prompts": [1, 2]},
                {"name": "FinalAnswerAgent", "data": "x" * 300, "prompts": []},
                {"name": "Empty", "data": None},
            ])
            rows = lab_support.summarize_trajectory(path, width=40)
            self.assertEqual([r["name"] for r in rows], ["Assistant_tool_calls", "FinalAnswerAgent", "Empty"])
            self.assertEqual(rows[0]["preview"], "get_account_revenue Acme")
            self.assertEqual(rows[0]["prompts"], 2)
            self.assertEqual(len(rows[1]["preview"]), 40)
            self.assertTrue(rows[1]["preview"].endswith("..."))
            self.assertEqual(rows[2]["preview"], "")
            table = lab_support.format_trajectory(rows)
            self.assertEqual(len(table.splitlines()), 3)
            self.assertIn("prompts=2", table)

    def test_format_empty(self):
        self.assertEqual(lab_support.format_trajectory([]), "(no steps recorded)")

    def test_missing_steps_key_gives_no_rows(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.json"
            path.write_text("{}")
            self.assertEqual(lab_support.summarize_trajectory(path), [])


class OutcomesTest(unittest.TestCase):
    def test_formats_stage_and_outcome(self):
        decision = SimpleNamespace(stage=SimpleNamespace(value="input"), outcome=SimpleNamespace(value="blocked"))
        self.assertEqual(lab_support.outcomes(SimpleNamespace(policy_decisions=[decision])), ["input:blocked"])


class LabSettingsTest(unittest.TestCase):
    def _root(self, env_text: str) -> tempfile.TemporaryDirectory:
        tmp = tempfile.TemporaryDirectory()
        (Path(tmp.name) / ".env").write_text(env_text, encoding="utf-8")
        return tmp

    def test_bad_profile_exits_with_message(self):
        with self._root("HARNESS_PROFILE=nope\n") as root, self.assertRaises(SystemExit) as ctx:
            lab_support.lab_settings(root=root)
        self.assertIn("ERROR", str(ctx.exception))

    def test_preflight_failure_exits(self):
        env = "HARNESS_PROFILE=local\nOPENAI_BASE_URL=http://127.0.0.1:9/v1\nMODEL_NAME=m\nOPENAI_API_KEY=k\n"
        with self._root(env) as root, self.assertRaises(SystemExit) as ctx:
            lab_support.lab_settings(root=root)
        self.assertIn("smoke_llm.sh", str(ctx.exception))

    def test_success_with_a_working_endpoint(self):
        with FakeLLM() as fake:
            env = f"HARNESS_PROFILE=local\nOPENAI_BASE_URL={fake.base_url}\nMODEL_NAME=fake-model\nOPENAI_API_KEY=k\n"
            with self._root(env) as root:
                settings = lab_support.lab_settings(root=root)
        self.assertEqual(settings.model_name, "fake-model")

    def test_preflight_can_be_skipped(self):
        env = "HARNESS_PROFILE=local\nOPENAI_BASE_URL=http://127.0.0.1:9/v1\nMODEL_NAME=m\nOPENAI_API_KEY=k\n"
        with self._root(env) as root:
            settings = lab_support.lab_settings(preflight=False, root=root)
        self.assertEqual(settings.profile, "local")


class RunTest(unittest.TestCase):
    def test_returns_value(self):
        async def work():
            return 7

        self.assertEqual(lab_support.run(work(), timeout=5), 7)

    def test_second_call_reuses_a_working_loop(self):
        async def work():
            return asyncio.get_running_loop()

        self.assertIs(lab_support.run(work()), lab_support.run(work()))

    def test_times_out(self):
        async def slow():
            await asyncio.sleep(5)

        with self.assertRaises(asyncio.TimeoutError):
            lab_support.run(slow(), timeout=0.05)


class ApprovalFlowTest(unittest.TestCase):
    """Real CUGA SDK + FakeLLM: the guarded tool runs only after approval (about 10 s per agent)."""

    def setUp(self):
        demo_tools.reset_demo_data()

    def _scenario(self, confirmed: bool):
        async def go(fake):
            settings = load_settings(env={
                "HARNESS_PROFILE": "local", "OPENAI_BASE_URL": fake.base_url,
                "OPENAI_API_KEY": "k", "MODEL_NAME": "fake-model",
            })
            agent = build_agent(settings, tools=[demo_tools.get_account_revenue, demo_tools.update_account],
                                execution_mode="function_calling", **lab_support.ISOLATED_POLICIES)
            await agent.policies.add_tool_approval(
                name="Approve writes", required_tools=["update_account"], approval_message="Writes need approval")
            first = await agent.invoke("add a renewal note to Acme", thread_id="t1")
            paused = await lab_support.pending_approval(agent, "t1")
            ran_before = list(demo_tools.UPDATES)
            second = await lab_support.respond_to_approval(agent, "t1", confirmed=confirmed)
            return first, paused, ran_before, second

        with FakeLLM([tool_call("update_account", account="Acme", note="renewal"), text("done")]) as fake:
            return lab_support.run(go(fake), timeout=150)

    def test_approved_call_runs_after_the_pause(self):
        first, paused, ran_before, second = self._scenario(True)
        self.assertTrue(paused)
        self.assertEqual(ran_before, [])
        self.assertIn("approval_required", str(lab_support.outcomes(first)))
        self.assertEqual(demo_tools.UPDATES, [("Acme", "renewal")])
        self.assertIn("approved", str(lab_support.outcomes(second)))

    def test_denied_call_never_runs(self):
        _, paused, _, second = self._scenario(False)
        self.assertTrue(paused)
        self.assertEqual(demo_tools.UPDATES, [])
        self.assertIn("denied", str(lab_support.outcomes(second)))


class RequireProfileTest(unittest.TestCase):
    def test_matching_profile_passes_silently(self):
        lab_support.require_profile(SimpleNamespace(profile="local"), "local")

    def test_other_profile_exits_with_the_command_to_run(self):
        with self.assertRaises(SystemExit) as ctx:
            lab_support.require_profile(SimpleNamespace(profile="hosted"), "local", lab="Lab A1")
        message = str(ctx.exception)
        self.assertIn("Lab A1", message)
        self.assertIn("scripts/use-profile.sh local", message)
        self.assertIn("--any-profile", message)

    def test_other_profile_is_allowed_with_a_note_for_a_dry_run(self):
        import contextlib
        import io

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            lab_support.require_profile(SimpleNamespace(profile="hosted"), "local", allow_other=True)
        self.assertIn("--any-profile", err.getvalue())


if __name__ == "__main__":
    unittest.main()
