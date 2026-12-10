"""llm_backends: configuration parsing, URL matching, probing a server and choosing a model."""
import unittest

from harness_core.fake_llm import FakeLLM
from harness_core.llm_backends import (
    Backend,
    BackendError,
    choose_model,
    find_backend,
    load_backends,
    match_backend,
    normalize_url,
    probe_models,
    public_url,
)

OLLAMA = "http://localhost:11434/v1"
LLAMA = "http://localhost:9931/v1"


class LoadBackendsTest(unittest.TestCase):
    def test_defaults_to_both_known_backends_in_order(self):
        backends = load_backends({"LLM_BACKEND_OLLAMA_URL": OLLAMA, "LLM_BACKEND_LLAMACPP_URL": LLAMA})
        self.assertEqual([b.id for b in backends], ["ollama", "llamacpp"])
        self.assertEqual([b.label for b in backends], ["Ollama", "llama.cpp"])
        self.assertTrue(all(b.configured for b in backends))

    def test_models_and_urls_are_read_per_backend(self):
        env = {
            "LLM_BACKENDS": "llamacpp",
            "LLM_BACKEND_LLAMACPP_URL": f" {LLAMA} ",
            "LLM_BACKEND_LLAMACPP_MODEL": "granite",
        }
        (backend,) = load_backends(env)
        self.assertEqual((backend.base_url, backend.default_model), (LLAMA, "granite"))

    def test_missing_or_placeholder_url_means_not_configured(self):
        backends = load_backends({"LLM_BACKEND_OLLAMA_URL": "http://changeme/v1", "LLM_BACKEND_LLAMACPP_MODEL": "<model>"})
        self.assertFalse(any(b.configured for b in backends))
        self.assertEqual(backends[1].default_model, "")

    def test_unknown_ids_are_logged_and_ignored_and_duplicates_collapsed(self):
        with self.assertLogs("harness_core.llm_backends", "WARNING") as logs:
            backends = load_backends({"LLM_BACKENDS": "ollama, vllm,OLLAMA,,"})
        self.assertEqual([b.id for b in backends], ["ollama"])
        self.assertIn("vllm", logs.output[0])

    def test_empty_list_gives_no_backends(self):
        self.assertEqual(load_backends({"LLM_BACKENDS": " , "}), [])


class UrlTest(unittest.TestCase):
    def test_normalize_merges_loopback_aliases_and_trailing_slash(self):
        self.assertEqual(normalize_url("http://127.0.0.1:9931/v1/"), normalize_url("HTTP://LocalHost:9931/v1"))
        self.assertEqual(normalize_url("http://[::1]:9931/v1"), normalize_url(LLAMA))

    def test_normalize_distinguishes_ports_paths_and_hosts(self):
        self.assertNotEqual(normalize_url(OLLAMA), normalize_url(LLAMA))
        self.assertNotEqual(normalize_url("http://localhost:9931/v1"), normalize_url("http://localhost:9931"))
        self.assertNotEqual(normalize_url("http://a.example/v1"), normalize_url("http://b.example/v1"))

    def test_normalize_of_garbage_is_empty(self):
        self.assertEqual(normalize_url(""), "")
        self.assertEqual(normalize_url("not a url"), "")

    def test_public_url_drops_credentials(self):
        self.assertEqual(public_url("http://user:secret@host.example:8080/v1/"), "http://host.example:8080/v1")  # nosecret: dummy
        self.assertNotIn("secret", public_url("http://user:secret@host.example/v1"))  # nosecret: dummy
        self.assertEqual(public_url(""), "")

    def test_public_url_keeps_ipv6_brackets(self):
        self.assertEqual(public_url("http://[::1]:9931/v1"), "http://[::1]:9931/v1")


class LookupTest(unittest.TestCase):
    def setUp(self):
        self.backends = [Backend("ollama", "Ollama", OLLAMA), Backend("llamacpp", "llama.cpp", ""), ]

    def test_find_backend(self):
        self.assertEqual(find_backend(self.backends, "ollama").label, "Ollama")
        with self.assertRaisesRegex(BackendError, "Unknown backend 'x'.*ollama, llamacpp"):
            find_backend(self.backends, "x")

    def test_match_backend_by_url(self):
        self.assertEqual(match_backend(self.backends, "http://127.0.0.1:11434/v1/").id, "ollama")

    def test_match_backend_ignores_unconfigured_custom_and_empty_urls(self):
        self.assertIsNone(match_backend(self.backends, ""))
        self.assertIsNone(match_backend(self.backends, "http://elsewhere.example/v1"))
        self.assertIsNone(match_backend([Backend("llamacpp", "llama.cpp", "")], ""))


class ProbeTest(unittest.TestCase):
    def test_lists_the_models_the_server_offers(self):
        with FakeLLM(models=["a", "b", ""]) as fake:
            self.assertEqual(probe_models(Backend("ollama", "Ollama", fake.base_url)), ["a", "b"])

    def test_unconfigured_backend_names_the_variable_to_set(self):
        with self.assertRaisesRegex(BackendError, "LLM_BACKEND_LLAMACPP_URL"):
            probe_models(Backend("llamacpp", "llama.cpp", ""))

    def test_unreachable_server_raises_backend_error_without_the_key(self):
        backend = Backend("llamacpp", "llama.cpp", "http://127.0.0.1:1/v1")
        with self.assertRaises(BackendError) as ctx:
            probe_models(backend, api_key="sk-very-secret", timeout=1)  # nosecret: dummy value, redaction is tested
        self.assertIn("llama.cpp", str(ctx.exception))
        self.assertNotIn("sk-very-secret", str(ctx.exception))


class ChooseModelTest(unittest.TestCase):
    backend = Backend("ollama", "Ollama", OLLAMA, default_model="b")

    def test_requested_model_must_be_offered(self):
        self.assertEqual(choose_model(self.backend, ["a", "b"], " a "), "a")
        with self.assertRaisesRegex(BackendError, "does not offer model 'z'.*a, b"):
            choose_model(self.backend, ["a", "b"], "z")

    def test_default_model_is_used_when_offered(self):
        self.assertEqual(choose_model(self.backend, ["a", "b"]), "b")

    def test_a_single_offered_model_is_taken(self):
        self.assertEqual(choose_model(Backend("llamacpp", "llama.cpp", LLAMA), ["only"]), "only")

    def test_ambiguous_choice_is_an_error(self):
        with self.assertRaisesRegex(BackendError, "Choose a model for Ollama; it offers 2"):
            choose_model(Backend("ollama", "Ollama", OLLAMA, default_model="gone"), ["a", "b"])

    def test_no_models_is_an_error(self):
        with self.assertRaisesRegex(BackendError, "reports no models"):
            choose_model(self.backend, [])


if __name__ == "__main__":
    unittest.main()
