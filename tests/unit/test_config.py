"""harness_core.config: env parsing, host classification, profile precedence."""
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from harness_core.config import (
    ProfileError,
    in_container,
    infer_profile,
    is_private_host,
    load_profile,
    load_settings,
    read_env_file,
)


class ReadEnvFileTest(unittest.TestCase):
    def test_parses_plain_pairs_comments_and_quotes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text('# c\n\nA=1\nB="two words"\nC=\'x\'\nBAD LINE\nD=a=b\n', encoding="utf-8")
            self.assertEqual(read_env_file(p), {"A": "1", "B": "two words", "C": "x", "D": "a=b"})

    def test_missing_file_gives_empty(self):
        self.assertEqual(read_env_file("/nonexistent/.env"), {})

    def test_variables_are_not_expanded(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("A=${B}\n", encoding="utf-8")
            self.assertEqual(read_env_file(p)["A"], "${B}")


class InContainerTest(unittest.TestCase):
    def check(self, marker_exists, assume_host):
        env = {} if assume_host is None else {"HARNESS_ASSUME_HOST": assume_host}
        with (
            mock.patch("harness_core.config.Path.exists", return_value=marker_exists),
            mock.patch.dict(os.environ, env),
        ):
            if assume_host is None:
                os.environ.pop("HARNESS_ASSUME_HOST", None)
            return in_container()

    def test_marker_files_mean_container_unless_assume_host_is_set(self):
        self.assertTrue(self.check(True, None))
        self.assertFalse(self.check(True, "1"))

    def test_other_values_of_assume_host_are_ignored(self):
        self.assertTrue(self.check(True, "yes"))

    def test_no_marker_file_means_host(self):
        self.assertFalse(self.check(False, None))


class PrivateHostTest(unittest.TestCase):
    def test_private_and_local_hosts(self):
        for host in ("localhost", "host.containers.internal", "host.docker.internal", "127.0.0.1",
                     "10.1.2.3", "192.168.0.5", "172.16.0.1", "::1"):
            self.assertTrue(is_private_host(host), host)

    def test_public_hosts(self):
        for host in ("api.openai.com", "8.8.8.8", "example.com", "", None):
            self.assertFalse(is_private_host(host), host)


class InferProfileTest(unittest.TestCase):
    def test_watsonx_wins(self):
        self.assertEqual(infer_profile({"WATSONX_APIKEY": "k", "OPENAI_BASE_URL": "http://localhost:1/v1"}), "watsonx")

    def test_private_url_is_local(self):
        env = {"OPENAI_BASE_URL": "http://host.containers.internal:9931/v1", "OPENAI_API_KEY": "x"}
        self.assertEqual(infer_profile(env), "local")

    def test_public_url_with_key_is_hosted(self):
        env = {"OPENAI_BASE_URL": "https://api.example.com/v1", "OPENAI_API_KEY": "x"}
        self.assertEqual(infer_profile(env), "hosted")

    def test_groq_key_is_hosted(self):
        self.assertEqual(infer_profile({"GROQ_API_KEY": "x"}), "hosted")

    def test_nothing_matches(self):
        self.assertIsNone(infer_profile({}))


class LoadProfileTest(unittest.TestCase):
    def test_explicit_beats_heuristic(self):
        env = {"HARNESS_PROFILE": "hosted", "WATSONX_APIKEY": "k"}
        self.assertEqual(load_profile(env), ("hosted", False))

    def test_unknown_explicit_value_raises_with_command(self):
        with self.assertRaises(ProfileError) as cm:
            load_profile({"HARNESS_PROFILE": "cloud"})
        self.assertIn("use-profile.sh", str(cm.exception))

    def test_inference_is_logged_and_flagged(self):
        with self.assertLogs("harness_core.config", level=logging.WARNING) as logs:
            self.assertEqual(load_profile({"GROQ_API_KEY": "x"}), ("hosted", True))
        self.assertIn("inferred profile hosted", logs.output[0])

    def test_nothing_raises_with_command(self):
        with self.assertRaises(ProfileError) as cm:
            load_profile({})
        self.assertIn("scripts/use-profile.sh", str(cm.exception))


class LoadSettingsTest(unittest.TestCase):
    def test_env_overrides_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text("HARNESS_PROFILE=local\nMODEL_NAME=from-file\nOPENAI_API_KEY=k\n", encoding="utf-8")
            s = load_settings(env={"MODEL_NAME": "from-env"}, env_file=p)
        self.assertEqual((s.profile, s.model_name, s.api_key, s.inferred), ("local", "from-env", "k", False))
        self.assertEqual(s.agent_setting_config, "")

    def test_redacted_hides_key_and_env(self):
        s = load_settings(env={"HARNESS_PROFILE": "hosted", "OPENAI_API_KEY": "super-secret"})
        shown = s.redacted()
        self.assertEqual(shown["api_key"], "set")
        self.assertNotIn("super-secret", repr(s))
        self.assertNotIn("super-secret", str(shown))


if __name__ == "__main__":
    unittest.main()
