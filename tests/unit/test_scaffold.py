"""Scaffold checks for ST-2: layout from plan section 4, .env.example coverage, git policy, no secrets."""
import re
import subprocess
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

EXPECTED_DIRS = [
    ".devcontainer", "src/harness_core", "scenarios/local", "scenarios/hosted", "scenarios/watsonx",
    "labs/00-hello-harness", "labs/01-hello-agent", "labs/02-policies", "labs/03-observability",
    "labs/04-supervisor", "labs/05-a2a", "labs/06-stretch-knowledge", "labs/scenario-labs",
    "scripts", "tests/unit", "tests/contract", "tests/live", "input", "output", "Docs",
]
REQUIRED_ENV_KEYS = [
    "HARNESS_PROFILE", "AGENT_SETTING_CONFIG", "MODEL_NAME", "LLM_BASE_URL", "OPENAI_API_KEY",
    "OPENAI_BASE_URL", "GATEWAY_TOKEN", "APP_START_CMD", "APP_HOST", "APP_PORT", "PROJECT_IMAGES",
]
# Values that look like real credentials (placeholders in .env.example must not match).
SECRET_PATTERNS = [r"sk-[A-Za-z0-9]{20,}", r"gsk_[A-Za-z0-9]{20,}", r"AKIA[0-9A-Z]{16}"]


def env_keys(text: str) -> dict[str, str]:
    """Return active (uncommented) KEY=VALUE pairs."""
    pairs = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            pairs[key] = value
    return pairs


class ScaffoldTest(unittest.TestCase):
    def test_expected_directories_exist(self):
        for d in EXPECTED_DIRS:
            self.assertTrue((ROOT / d).is_dir(), f"missing directory {d}")

    def test_scenarios_are_python_packages(self):
        for name in ("local", "hosted", "watsonx"):
            self.assertTrue((ROOT / "scenarios" / name / "__init__.py").is_file())

    def test_io_folders_are_tracked(self):
        for d in ("input", "output"):
            self.assertTrue((ROOT / d / ".gitkeep").is_file())

    def test_env_example_covers_required_keys(self):
        keys = env_keys((ROOT / ".env.example").read_text())
        for key in REQUIRED_ENV_KEYS:
            self.assertIn(key, keys, f"{key} missing from .env.example")

    def test_env_example_has_no_real_looking_secret(self):
        text = (ROOT / ".env.example").read_text()
        for pattern in SECRET_PATTERNS:
            self.assertIsNone(re.search(pattern, text), f"secret-like value matches {pattern}")

    def test_env_example_never_uses_port_5000(self):
        for key, value in env_keys((ROOT / ".env.example").read_text()).items():
            if key.endswith("PORT"):
                self.assertNotEqual(value, "5000", f"{key} uses macOS-reserved port 5000")

    def test_gitignore_policy(self):
        lines = (ROOT / ".gitignore").read_text().splitlines()
        for entry in (".env", "_*/", ".venv/", "AGENTS.md", ".bob/mcp.json", "input/*", "output/*"):
            self.assertIn(entry, lines, f"{entry} missing from .gitignore")
        self.assertIn("!.env.example", lines)
        # plan ST-2: profile marker is ignored; .env.bak / _sources/ are covered by `.env.*` and `_*/`
        self.assertIn(".active-profile", lines)

    def test_env_example_values_are_container_safe(self):
        # ADR 23: --env-file keeps quotes and does not expand ${VAR}. APP_START_CMD is the one documented exception
        # because only the bash lifecycle scripts read it (they source .env).
        for key, value in env_keys((ROOT / ".env.example").read_text()).items():
            self.assertNotIn("${", value, f"{key} uses interpolation that --env-file will not expand")
            if key != "APP_START_CMD":
                self.assertFalse(value.startswith(('"', "'")), f"{key} is quoted; --env-file keeps the quotes")

    def test_cleanup_images_script_is_valid_and_covers_devcontainer_artifacts(self):
        path = ROOT / "scripts" / "cleanup-images.sh"
        self.assertEqual(subprocess.run(["bash", "-n", str(path)], check=False).returncode, 0)
        text = path.read_text()
        for artifact in ("vsc-devcontainer-agentharness-", "agent-harness-venv", "agent-harness-uv-cache"):
            self.assertIn(artifact, text)

    def test_lifecycle_scripts_are_executable(self):
        for name in ("start.sh", "stop.sh", "cleanup.sh", "cleanup-images.sh"):
            path = ROOT / "scripts" / name
            self.assertTrue(path.is_file(), f"{name} missing")
            self.assertTrue(path.stat().st_mode & 0o111, f"{name} not executable")

    def test_pyproject_pins_cuga_and_cpu_torch(self):
        data = tomllib.loads((ROOT / "pyproject.toml").read_text())
        deps = data["project"]["dependencies"]
        self.assertIn("cuga==0.4.6", deps)
        # ST-1 finding: torch must be a direct dependency for the CPU index to apply.
        for pkg in ("torch", "torchvision"):
            self.assertIn(pkg, deps)
            self.assertEqual(data["tool"]["uv"]["sources"][pkg], {"index": "pytorch-cpu"})
        index = data["tool"]["uv"]["index"][0]
        self.assertEqual(index["name"], "pytorch-cpu")
        self.assertTrue(index["explicit"])

    def test_readme_has_license_and_docs_exist(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("## License", readme)
        self.assertIn("```mermaid", readme)
        for doc in ("Quickstart.md", "Architecture.md", "agent-harness-devcontainer-plan.md"):
            self.assertTrue((ROOT / "Docs" / doc).is_file(), f"Docs/{doc} missing")


if __name__ == "__main__":
    unittest.main()
