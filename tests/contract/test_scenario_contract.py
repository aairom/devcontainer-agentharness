"""Scenario folder contract (plan section 4): every scenario has the same shape and safe content."""
import re
import tomllib
import unittest
from pathlib import Path

from harness_core.config import KNOWN_PROFILES
from harness_core.profile_env import SCENARIO_FIELDS, list_scenarios, load_scenario, parse_env_raw

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_FILES = [
    "__init__.py", "scenario.toml", ".env.template", "provider.py", "README.md", "TROUBLESHOOTING.md",
    "tests/test_provider.py",
]
# Values that look like real credentials (placeholders must not match).
SECRET_PATTERNS = [r"sk-[A-Za-z0-9]{20,}", r"gsk_[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}", r"eyJ[A-Za-z0-9_-]{20,}"]
SECRET_KEY_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD")
SETTINGS_DIR = ROOT / ".venv/lib/python3.12/site-packages/cuga/configurations/models"


def scenario_names():
    return sorted(KNOWN_PROFILES)


class ScenarioContractTest(unittest.TestCase):
    def test_exactly_the_known_profiles_exist(self):
        self.assertEqual(list_scenarios(ROOT), scenario_names())

    def test_each_scenario_has_the_same_files(self):
        for name in scenario_names():
            for rel in REQUIRED_FILES:
                self.assertTrue((ROOT / "scenarios" / name / rel).is_file(), f"scenarios/{name}/{rel} is missing")

    def test_shared_template_exists(self):
        self.assertTrue((ROOT / "scenarios/shared.env.template").is_file())
        self.assertTrue((ROOT / "scenarios/README.md").is_file())

    def test_scenario_toml_fields_and_name_match_folder(self):
        for name in scenario_names():
            data = tomllib.loads((ROOT / "scenarios" / name / "scenario.toml").read_text())
            self.assertEqual(set(SCENARIO_FIELDS) - set(data), set(), name)
            self.assertEqual(data["name"], name)
            self.assertTrue(load_scenario(name, ROOT).smoke_prompt)

    def test_template_sets_profile_and_covers_required_env(self):
        for name in scenario_names():
            scenario = load_scenario(name, ROOT)
            template = scenario.template_path.read_text()
            keys = parse_env_raw(template)
            self.assertEqual(keys.get("HARNESS_PROFILE"), name)
            # the shared template is merged in too, so check the union
            keys.update(parse_env_raw((ROOT / "scenarios/shared.env.template").read_text()))
            for required in scenario.required_env:
                self.assertIn(required, keys, f"{name}: required_env {required} missing from .env.template")

    def test_templates_contain_only_placeholders(self):
        for path in [ROOT / "scenarios/shared.env.template", *(ROOT / "scenarios" / n / ".env.template" for n in scenario_names())]:
            text = path.read_text()
            for pattern in SECRET_PATTERNS:
                self.assertIsNone(re.search(pattern, text), f"{path.name} looks like it holds a secret ({pattern})")
            for key, value in parse_env_raw(text).items():
                if any(h in key for h in SECRET_KEY_HINTS) and key != "GATEWAY_TOKEN":
                    self.assertTrue(
                        value.startswith(("your-", "changeme", "local-not-used", "generate-")), f"{path}: {key}={value!r}"
                    )

    def test_templates_are_plain_key_value_for_env_file(self):
        """--env-file semantics (ADR 23): no ${VAR} expansion and no quotes, except APP_START_CMD in the shared file."""
        for name in scenario_names():
            for key, value in parse_env_raw((ROOT / "scenarios" / name / ".env.template").read_text()).items():
                self.assertNotIn("${", value, f"{name}: {key}")
                self.assertFalse(value[:1] in "\"'", f"{name}: {key} is quoted")

    def test_default_agent_setting_matches_template_and_exists_in_cuga(self):
        for name in scenario_names():
            scenario = load_scenario(name, ROOT)
            template_value = parse_env_raw(scenario.template_path.read_text())["AGENT_SETTING_CONFIG"]
            self.assertEqual(template_value, scenario.default_agent_setting, name)
            if SETTINGS_DIR.is_dir():
                self.assertTrue((SETTINGS_DIR / scenario.default_agent_setting).is_file(), scenario.default_agent_setting)

    def test_provider_is_loadable_and_follows_the_protocol(self):
        from harness_core.backend import BackendProvider, load_provider

        for name in scenario_names():
            provider = load_provider(name)
            self.assertIsInstance(provider, BackendProvider, name)
            self.assertEqual(
                provider.env_defaults().get("AGENT_SETTING_CONFIG"), load_scenario(name, ROOT).default_agent_setting
            )
            self.assertGreater(len(provider.describe()), 40)

    def test_docs_have_the_expected_sections(self):
        for name in scenario_names():
            readme = (ROOT / "scenarios" / name / "README.md").read_text()
            trouble = (ROOT / "scenarios" / name / "TROUBLESHOOTING.md").read_text()
            for heading in ("## Setup", "## Decisions", "## CUGA wiring"):
                self.assertIn(heading, readme, f"{name}/README.md lacks {heading}")
            self.assertIn("| Symptom |", trouble, f"{name}/TROUBLESHOOTING.md lacks the symptom table")

    def test_readme_lists_every_scenario(self):
        text = (ROOT / "scenarios/README.md").read_text()
        for name in scenario_names():
            self.assertIn(f"scenarios/{name}", text)


if __name__ == "__main__":
    unittest.main()
