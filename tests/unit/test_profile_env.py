"""harness_core.profile_env: scenario loading and the .env merge policy used by scripts/use-profile.sh."""
import os
import stat
import tempfile
import unittest
from pathlib import Path

from harness_core.profile_env import (
    ScenarioError,
    list_scenarios,
    load_scenario,
    main,
    parse_env_raw,
    render_env,
    use_profile,
)

SHARED = "# shared\nGATEWAY_TOKEN=generate-with-openssl-rand-hex-32\nAPP_PORT=7860\n"
LOCAL = "HARNESS_PROFILE=local\nOPENAI_BASE_URL=http://host.containers.internal:9931/v1\nOPENAI_API_KEY=local-not-used\nMODEL_NAME=changeme-model-name\n"
HOSTED = "HARNESS_PROFILE=hosted\nOPENAI_BASE_URL=https://api.example.com/v1\nOPENAI_API_KEY=your-api-key\nMODEL_NAME=changeme-model-name\nGROQ_API_KEY=your-groq-key\n"
TOML = 'name = "{n}"\ntitle = "T {n}"\nrequired_env = ["MODEL_NAME"]\noptional_env = []\ndefault_agent_setting = "s.toml"\nsmoke_prompt = "hi"\nnotes = "n"\n'


def fixed_token():
    return "TOKEN"


class RenderEnvTest(unittest.TestCase):
    def render(self, template, current, profile="local", snapshot=None):
        return parse_env_raw(render_env(profile, SHARED, template, current, snapshot, fixed_token))

    def test_fresh_env_takes_template_and_generates_token(self):
        out = self.render(LOCAL, {})
        self.assertEqual(out["HARNESS_PROFILE"], "local")
        self.assertEqual(out["GATEWAY_TOKEN"], "TOKEN")
        self.assertEqual(out["MODEL_NAME"], "changeme-model-name")

    def test_same_profile_keeps_user_values_but_not_over_placeholders(self):
        current = {"HARNESS_PROFILE": "local", "MODEL_NAME": "granite4.2:latest", "APP_PORT": "9000",
                   "GATEWAY_TOKEN": "keepme", "OPENAI_API_KEY": "changeme"}
        out = self.render(LOCAL, current)
        self.assertEqual(out["MODEL_NAME"], "granite4.2:latest")
        self.assertEqual(out["APP_PORT"], "9000")
        self.assertEqual(out["GATEWAY_TOKEN"], "keepme")
        self.assertEqual(out["OPENAI_API_KEY"], "local-not-used")  # placeholder is never preserved

    def test_real_secret_is_never_replaced_by_placeholder(self):
        out = self.render(HOSTED, {"HARNESS_PROFILE": "hosted", "OPENAI_API_KEY": "real-secret-value"}, "hosted")
        self.assertEqual(out["OPENAI_API_KEY"], "real-secret-value")

    def test_switch_resets_backend_keys_but_keeps_portable_ones(self):
        current = {"HARNESS_PROFILE": "local", "MODEL_NAME": "granite4.2:latest", "APP_PORT": "9000",
                   "OPENAI_BASE_URL": "http://localhost:11434/v1", "GROQ_API_KEY": "gk-real", "EXTRA": "x"}
        out = self.render(HOSTED, current, "hosted")
        self.assertEqual(out["HARNESS_PROFILE"], "hosted")
        self.assertEqual(out["MODEL_NAME"], "changeme-model-name")
        self.assertEqual(out["OPENAI_BASE_URL"], "https://api.example.com/v1")
        self.assertEqual(out["APP_PORT"], "9000")
        self.assertEqual(out["GROQ_API_KEY"], "gk-real")
        self.assertEqual(out["EXTRA"], "x")  # unknown real values survive in a trailing block

    def test_switch_restores_snapshot_of_target_profile(self):
        snap = {"MODEL_NAME": "my-hosted-model", "OPENAI_API_KEY": "sk-mine", "APP_PORT": "1111"}
        out = self.render(HOSTED, {"HARNESS_PROFILE": "local"}, "hosted", snap)
        self.assertEqual(out["MODEL_NAME"], "my-hosted-model")
        self.assertEqual(out["OPENAI_API_KEY"], "sk-mine")
        self.assertEqual(out["APP_PORT"], "7860")  # only backend-owned keys are restored from a snapshot

    def test_quoted_values_are_kept_verbatim(self):
        shared = 'APP_START_CMD="uv run cuga start demo"\n'
        text = render_env("local", shared, LOCAL, {"HARNESS_PROFILE": "local", "APP_START_CMD": '"uv run other"'},
                          None, fixed_token)
        self.assertIn('APP_START_CMD="uv run other"', text)


class UseProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sc = self.root / "scenarios"
        for name, tpl in (("local", LOCAL), ("hosted", HOSTED)):
            (sc / name).mkdir(parents=True)
            (sc / name / "scenario.toml").write_text(TOML.format(n=name))
            (sc / name / ".env.template").write_text(tpl)
        (sc / "shared.env.template").write_text(SHARED)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_and_loads(self):
        self.assertEqual(list_scenarios(self.root), ["hosted", "local"])
        self.assertEqual(load_scenario("local", self.root).required_env, ("MODEL_NAME",))

    def test_missing_and_malformed_scenarios(self):
        with self.assertRaises(ScenarioError) as cm:
            load_scenario("nope", self.root)
        self.assertIn("hosted, local", str(cm.exception))
        (self.root / "scenarios/local/scenario.toml").write_text('name = "local"\n')
        with self.assertRaises(ScenarioError):
            load_scenario("local", self.root)
        (self.root / "scenarios/local/scenario.toml").write_text("not = [toml")
        with self.assertRaises(ScenarioError):
            load_scenario("local", self.root)

    def test_writes_env_private_backup_and_active_profile(self):
        env = use_profile("local", self.root)
        self.assertEqual(stat.S_IMODE(os.stat(env).st_mode), 0o600)
        self.assertEqual((self.root / ".active-profile").read_text().strip(), "local")
        self.assertFalse((self.root / ".env.bak").exists())
        env.write_text(env.read_text().replace("changeme-model-name", "granite4.2:latest"))
        use_profile("local", self.root)
        self.assertTrue((self.root / ".env.bak").is_file())
        self.assertIn("MODEL_NAME=granite4.2:latest", env.read_text())  # idempotent: value kept

    def test_round_trip_local_hosted_local_restores_values(self):
        env = use_profile("local", self.root)
        env.write_text(env.read_text().replace("changeme-model-name", "granite4.2:latest"))
        use_profile("hosted", self.root)
        self.assertIn("MODEL_NAME=changeme-model-name", env.read_text())
        self.assertTrue((self.root / ".env.saved-local").is_file())
        self.assertEqual(stat.S_IMODE(os.stat(self.root / ".env.saved-local").st_mode), 0o600)
        use_profile("local", self.root)
        self.assertIn("MODEL_NAME=granite4.2:latest", env.read_text())
        self.assertIn("HARNESS_PROFILE=local", env.read_text())

    def test_unknown_profile_is_an_error_and_writes_nothing(self):
        with self.assertRaises(ScenarioError):
            use_profile("nope", self.root)
        self.assertFalse((self.root / ".env").exists())

    def test_cli_list_and_use_error_exit_codes(self):
        self.assertEqual(main(["list"]), 0)
        self.assertEqual(main(["use", "definitely-not-a-profile"]), 2)


if __name__ == "__main__":
    unittest.main()
