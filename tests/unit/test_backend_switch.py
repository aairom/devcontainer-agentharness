"""backend_switch: validate, apply, verify, roll back, with a fake runtime port (no CUGA needed)."""
import asyncio
import unittest

from harness_core.backend_switch import BackendSwitcher, SwitchResult
from harness_core.llm_backends import Backend, BackendError

OLLAMA = "http://localhost:11434/v1"
LLAMA = "http://localhost:9931/v1"
LOG = "harness_core.llm_backends"


class FakePort:
    """In-memory runtime. ``fail_apply`` / ``drift`` / ``fail_restore`` inject the failures under test."""

    def __init__(self, url=OLLAMA, model="llama3"):
        self.saved = (url, model)
        self.running = (url, model)
        self.fail_apply = None
        self.drift = None  # the running agent ends up here instead of at the target
        self.fail_restore = None
        self.calls = []

    async def current(self):
        return self.saved

    async def active(self):
        return self.running

    async def snapshot(self):
        self.calls.append("snapshot")
        return {"saved": self.saved, "running": self.running}

    async def apply(self, base_url, model):
        self.calls.append("apply")
        self.saved = (base_url, model)  # persisted before the rebuild, as the real port does
        if self.fail_apply:
            raise self.fail_apply
        self.running = self.drift or (base_url, model)

    async def restore(self, snapshot):
        self.calls.append("restore")
        if self.fail_restore:
            raise self.fail_restore
        self.saved, self.running = snapshot["saved"], snapshot["running"]


def probe_factory(offers):
    """A probe returning the models per backend id, or raising BackendError for a value that is an exception."""

    def probe(backend, api_key="", **kwargs):
        offered = offers[backend.id]
        if isinstance(offered, Exception):
            raise offered
        return offered

    return probe


def run(coro):
    return asyncio.run(coro)


class SwitcherTestCase(unittest.TestCase):
    def make(self, port=None, offers=None, api_key=""):
        self.port = port or FakePort()
        backends = [Backend("ollama", "Ollama", OLLAMA, "llama3"), Backend("llamacpp", "llama.cpp", LLAMA)]
        offers = offers or {"ollama": ["llama3", "granite"], "llamacpp": ["gguf-model"]}
        return BackendSwitcher(backends, self.port, api_key=api_key, probe=probe_factory(offers))


class SwitchTest(SwitcherTestCase):
    def test_successful_switch_persists_rebuilds_and_verifies(self):
        switcher = self.make()
        with self.assertLogs(LOG, "INFO") as logs:
            result = run(switcher.switch("llamacpp"))
        self.assertEqual((result.kind, result.backend, result.model), ("ok", "llamacpp", "gguf-model"))
        self.assertTrue(result.ok)
        self.assertEqual(result.http_status, 200)
        self.assertEqual(self.port.saved, (LLAMA, "gguf-model"))
        self.assertEqual(self.port.running, (LLAMA, "gguf-model"))
        self.assertEqual(self.port.calls, ["snapshot", "apply"])
        self.assertTrue(any("LLM backend is now llamacpp" in line for line in logs.output))

    def test_model_can_be_chosen_on_the_same_backend(self):
        result = run(self.make().switch("ollama", "granite"))
        self.assertEqual((result.kind, result.model), ("ok", "granite"))
        self.assertEqual(self.port.running, (OLLAMA, "granite"))

    def test_same_target_is_reported_as_unchanged_and_touches_nothing(self):
        result = run(self.make().switch("ollama", "llama3"))
        self.assertEqual(result.kind, "unchanged")
        self.assertTrue(result.ok)
        self.assertEqual(self.port.calls, [])

    def test_saved_but_not_running_is_not_unchanged(self):
        port = FakePort()
        port.running = (OLLAMA, "other")  # a rebuild failed earlier: saved and running differ
        result = run(self.make(port).switch("ollama", "llama3"))
        self.assertEqual(result.kind, "ok")
        self.assertEqual(port.running, (OLLAMA, "llama3"))

    def test_a_custom_url_is_replaced_by_a_known_backend(self):
        result = run(self.make(FakePort("http://custom.example/v1", "x")).switch("ollama", "llama3"))
        self.assertEqual(result.kind, "ok")
        self.assertEqual(self.port.saved, (OLLAMA, "llama3"))


class RejectionTest(SwitcherTestCase):
    def assert_rejected(self, result, text):
        self.assertEqual(result.kind, "rejected")
        self.assertFalse(result.ok)
        self.assertEqual(result.http_status, 400)
        self.assertIn(text, result.message)
        self.assertEqual(self.port.calls, [], "a rejected switch must not touch the runtime")
        self.assertEqual(self.port.saved, (OLLAMA, "llama3"))

    def test_unknown_backend(self):
        with self.assertLogs(LOG, "WARNING"):
            self.assert_rejected(run(self.make().switch("vllm")), "Unknown backend")

    def test_unreachable_backend(self):
        switcher = self.make(offers={"ollama": ["a"], "llamacpp": BackendError("llama.cpp at http://x is not reachable")})
        with self.assertLogs(LOG, "WARNING"):
            self.assert_rejected(run(switcher.switch("llamacpp")), "not reachable")

    def test_model_not_offered(self):
        with self.assertLogs(LOG, "WARNING"):
            self.assert_rejected(run(self.make().switch("ollama", "nope")), "does not offer model 'nope'")

    def test_model_required_when_several_are_offered_and_no_default(self):
        switcher = self.make(offers={"ollama": ["a", "b"], "llamacpp": ["m"]})
        switcher.backends[0] = Backend("ollama", "Ollama", OLLAMA)
        with self.assertLogs(LOG, "WARNING"):
            self.assert_rejected(run(switcher.switch("ollama")), "Choose a model")


class RollbackTest(SwitcherTestCase):
    def test_apply_error_restores_the_previous_backend(self):
        port = FakePort()
        port.fail_apply = RuntimeError("rebuild exploded")
        switcher = self.make(port)
        with self.assertLogs(LOG, "WARNING") as logs:
            result = run(switcher.switch("llamacpp"))
        self.assertEqual((result.kind, result.rolled_back, result.http_status), ("failed", True, 502))
        self.assertIn("rebuild exploded", result.message)
        self.assertIn("previous backend is still in use", result.message)
        self.assertEqual(port.calls, ["snapshot", "apply", "restore"])
        self.assertEqual((port.saved, port.running), ((OLLAMA, "llama3"), (OLLAMA, "llama3")))
        text = "\n".join(logs.output)
        self.assertIn("backend switch to llamacpp failed", text)
        self.assertIn("restored the previous LLM backend", text)

    def test_running_agent_that_does_not_match_the_target_is_a_failure(self):
        """CUGA only logs a failed rebuild and falls back to defaults; the switcher must notice."""
        port = FakePort()
        port.drift = (OLLAMA, "llama3")
        with self.assertLogs(LOG, "ERROR"):
            result = run(self.make(port).switch("llamacpp"))
        self.assertEqual((result.kind, result.rolled_back), ("failed", True))
        self.assertIn("running agent reports", result.message)
        self.assertEqual(port.saved, (OLLAMA, "llama3"))

    def test_a_running_agent_with_no_model_at_all_is_a_failure(self):
        port = FakePort()
        port.drift = ("", "")
        with self.assertLogs(LOG, "ERROR"):
            result = run(self.make(port).switch("llamacpp"))
        self.assertEqual(result.kind, "failed")
        self.assertIn("no URL", result.message)

    def test_failed_restore_is_critical_and_tells_the_operator_to_restart(self):
        port = FakePort()
        port.fail_apply = RuntimeError("boom")
        port.fail_restore = OSError("disk full")
        with self.assertLogs(LOG, "CRITICAL") as logs:
            result = run(self.make(port).switch("llamacpp"))
        self.assertEqual((result.kind, result.rolled_back), ("failed", False))
        self.assertIn("could not be restored", result.message)
        self.assertIn("scripts/stop.sh", result.message)
        self.assertIn("disk full", "\n".join(logs.output))

    def test_a_base_exception_type_other_than_exception_is_not_swallowed(self):
        port = FakePort()
        port.fail_apply = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            run(self.make(port).switch("llamacpp"))


class StatusTest(SwitcherTestCase):
    def test_reports_reachability_models_selection_and_sync(self):
        switcher = self.make(offers={"ollama": ["llama3", "granite"], "llamacpp": BackendError("llama.cpp is not reachable")})
        data = run(switcher.status())
        ollama, llama = data["backends"]
        self.assertEqual((ollama["reachable"], ollama["models"], ollama["defaultModel"]), (True, ["llama3", "granite"], "llama3"))
        self.assertEqual((llama["reachable"], llama["models"]), (False, []))
        self.assertIn("not reachable", llama["error"])
        self.assertEqual(data["selected"], {"backend": "ollama", "model": "llama3", "baseUrl": OLLAMA, "custom": False})
        self.assertTrue(data["inSync"])

    def test_unconfigured_backend_is_not_probed(self):
        switcher = self.make()
        switcher.backends[1] = Backend("llamacpp", "llama.cpp", "")
        llama = run(switcher.status())["backends"][1]
        self.assertFalse(llama["configured"])
        self.assertIn("LLM_BACKEND_LLAMACPP_URL", llama["error"])

    def test_custom_url_and_out_of_sync_are_visible(self):
        port = FakePort("http://custom.example/v1", "x")
        port.running = (OLLAMA, "llama3")
        data = run(self.make(port).status())
        self.assertEqual((data["selected"]["backend"], data["selected"]["custom"]), ("", True))
        self.assertFalse(data["inSync"])
        self.assertEqual(data["running"], {"model": "llama3", "baseUrl": OLLAMA})

    def test_urls_with_credentials_are_never_exposed(self):
        port = FakePort("http://u:pw@localhost:11434/v1", "m")
        text = str(run(self.make(port).status()))
        self.assertNotIn("pw", text.replace("pwd", ""))

    def test_status_probe_uses_the_short_timeout(self):
        seen = []

        def probe(backend, api_key="", **kwargs):
            seen.append(kwargs)
            return ["m"]

        switcher = BackendSwitcher([Backend("ollama", "Ollama", OLLAMA)], FakePort(), probe=probe, status_timeout=0.7)
        run(switcher.status())
        self.assertEqual(seen, [{"timeout": 0.7}])


class SecurityAndConcurrencyTest(SwitcherTestCase):
    def test_logs_and_results_never_contain_the_api_key(self):
        port = FakePort()
        port.fail_apply = RuntimeError("rebuild exploded")
        switcher = self.make(port, api_key="sk-very-secret")  # nosecret: dummy value, the test proves it is redacted
        with self.assertLogs(LOG, "DEBUG") as logs:
            result = run(switcher.switch("llamacpp"))
            run(switcher.status())
            logging_text = "\n".join(logs.output)
        self.assertNotIn("sk-very-secret", logging_text + str(result.as_dict()))

    def test_api_key_is_passed_to_the_probe(self):
        keys = []

        def probe(backend, api_key="", **kwargs):
            keys.append(api_key)
            return ["m"]

        switcher = BackendSwitcher([Backend("ollama", "Ollama", OLLAMA)], FakePort(), api_key="k", probe=probe)
        run(switcher.switch("ollama", "m"))
        self.assertEqual(keys, ["k"])

    def test_concurrent_switches_are_serialised(self):
        events = []

        class SlowPort(FakePort):
            async def apply(self, base_url, model):
                events.append(f"start {model}")
                await asyncio.sleep(0.05)
                await super().apply(base_url, model)
                events.append(f"end {model}")

        async def both(switcher):
            return await asyncio.gather(switcher.switch("ollama", "granite"), switcher.switch("llamacpp"))

        results = run(both(self.make(SlowPort())))
        self.assertEqual([r.kind for r in results], ["ok", "ok"])
        self.assertEqual(events, ["start granite", "end granite", "start gguf-model", "end gguf-model"])


class SwitchResultTest(unittest.TestCase):
    def test_as_dict_uses_camel_case_and_hides_credentials(self):
        data = SwitchResult("ok", "m", "ollama", "x", "http://u:pw@h:1/v1").as_dict()
        self.assertEqual(data["baseUrl"], "http://h:1/v1")
        self.assertEqual(set(data), {"ok", "kind", "message", "backend", "model", "baseUrl", "rolledBack"})
        self.assertIsNone(data["rolledBack"])

    def test_status_codes(self):
        codes = {k: SwitchResult(k, "").http_status for k in ("ok", "unchanged", "rejected", "failed")}
        self.assertEqual(codes, {"ok": 200, "unchanged": 200, "rejected": 400, "failed": 502})


if __name__ == "__main__":
    unittest.main()
