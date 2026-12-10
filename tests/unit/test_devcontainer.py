"""ST-3 checks: the dev container files satisfy the plan (section 7) and the ST-1 findings, offline."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DC = ROOT / ".devcontainer"
LINT = ROOT / ".bob/skills/container-images/scripts/lint_containerfile.sh"


def load_jsonc(path: Path) -> dict:
    """Parse JSON with // line comments (devcontainer.json is JSONC). Only whole-line comments are stripped."""
    lines = [ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("//")]
    return json.loads("\n".join(lines))


class ContainerfileTest(unittest.TestCase):
    def setUp(self):
        self.text = (DC / "Containerfile").read_text()
        self.froms = re.findall(r"^FROM\s+(\S+)", self.text, re.MULTILINE)

    def test_passes_project_linter(self):
        result = subprocess.run(["bash", str(LINT), str(DC / "Containerfile")], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("WARN", result.stdout)

    def test_multi_stage_and_digest_pinned_base(self):
        self.assertGreaterEqual(len(self.froms), 2)
        for ref in self.froms:
            self.assertRegex(ref, r"@sha256:[0-9a-f]{64}$", f"{ref} is not pinned by digest")

    def test_runs_as_non_root_with_fixed_ids(self):
        self.assertRegex(self.text, r"(?m)^USER\s+\$\{USERNAME\}")
        self.assertIn("ARG USER_UID=1000", self.text)
        self.assertNotRegex(self.text, r"(?mi)^USER\s+(root|0)\b")

    def test_uv_is_glibc_wheel_not_musl_image(self):
        # ADR 22: ghcr.io/astral-sh/uv (static musl) failed DNS on the Podman VM.
        self.assertNotIn("ghcr.io/astral-sh/uv", "\n".join(self.froms))
        self.assertRegex(self.text, r"pip install --no-cache-dir --prefix=/install uv==\d+\.\d+\.\d+")

    def test_no_secrets_or_env_copy(self):
        self.assertNotRegex(self.text, r"(?m)^\s*COPY\s+.*\.env")
        self.assertNotRegex(self.text, r"(?mi)^\s*(ENV|ARG)\s+\w*(KEY|SECRET|TOKEN|PASSWORD)")

    def test_apt_packages_pinned_and_cleaned(self):
        self.assertIn("rm -rf /var/lib/apt/lists", self.text)
        for pkg in ("git", "curl", "jq", "ca-certificates", "procps", "lsof"):
            self.assertRegex(self.text, rf"\b{re.escape(pkg)}=\S+", f"{pkg} not version pinned")


class DevcontainerJsonTest(unittest.TestCase):
    def setUp(self):
        self.cfg = load_jsonc(DC / "devcontainer.json")

    def test_builds_the_shared_containerfile(self):
        self.assertEqual(self.cfg["build"]["dockerfile"], "Containerfile")
        self.assertTrue((DC / self.cfg["build"]["dockerfile"]).is_file())

    def test_env_file_is_created_before_use(self):
        self.assertTrue(any("--env-file" in a and ".env" in a for a in self.cfg["runArgs"]))
        self.assertIn(".env.example", self.cfg["initializeCommand"])

    def test_host_gateway_alias_for_linux_docker(self):
        self.assertIn("--add-host=host.docker.internal:host-gateway", self.cfg["runArgs"])

    def test_named_volumes_for_venv_and_uv_cache(self):
        mounts = " ".join(self.cfg["mounts"])
        self.assertIn("target=/workspace/.venv,type=volume", mounts)
        self.assertIn("target=/home/harness/.cache/uv,type=volume", mounts)

    def test_non_root_user(self):
        self.assertEqual(self.cfg["remoteUser"], "harness")
        self.assertEqual(self.cfg["containerUser"], "harness")

    def test_forwarded_ports_never_5000(self):
        self.assertEqual(self.cfg["forwardPorts"], [7860, 8001, 8002])
        self.assertNotIn(5000, self.cfg["forwardPorts"])
        self.assertEqual(set(map(str, self.cfg["forwardPorts"])), set(self.cfg["portsAttributes"]))

    def test_post_create_command_points_to_existing_executable_script(self):
        self.assertEqual(self.cfg["postCreateCommand"], "bash .devcontainer/post-create.sh")
        script = DC / "post-create.sh"
        self.assertTrue(script.is_file())
        self.assertTrue(script.stat().st_mode & 0o111, "post-create.sh not executable")

    def test_required_vscode_extensions(self):
        ext = self.cfg["customizations"]["vscode"]["extensions"]
        for name in ("ms-python.python", "charliermarsh.ruff", "redhat.vscode-yaml", "tamasfe.even-better-toml", "humao.rest-client"):
            self.assertIn(name, ext)


class PostCreateScriptTest(unittest.TestCase):
    def setUp(self):
        self.text = (DC / "post-create.sh").read_text()

    def test_valid_bash_syntax(self):
        result = subprocess.run(["bash", "-n", str(DC / "post-create.sh")], check=False, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_installs_from_lockfile_with_dev_group(self):
        self.assertIn("uv sync --frozen --group dev", self.text)

    def test_never_uses_pip(self):
        self.assertNotRegex(self.text, r"\bpip3? install\b")


if __name__ == "__main__":
    unittest.main()
