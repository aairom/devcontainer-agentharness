"""harness_core.fake_llm: scripted behavior of the test double itself."""
import unittest

from harness_core.fake_llm import FakeLLM, text
from harness_core.llm_client import ChatClient, LLMError


class FakeLLMTest(unittest.TestCase):
    def test_script_repeats_last_step_unless_strict(self):
        with FakeLLM([text("a"), text("b")]) as fake:
            c = ChatClient(fake.base_url, model="m")
            got = [c.chat([{"role": "user", "content": "x"}]).content for _ in range(3)]
        self.assertEqual(got, ["a", "b", "b"])

    def test_strict_script_exhaustion_is_an_error(self):
        with FakeLLM([text("a")], strict=True) as fake:
            c = ChatClient(fake.base_url, model="m")
            c.chat([{"role": "user", "content": "x"}])
            with self.assertRaises(LLMError):
                c.chat([{"role": "user", "content": "x"}])


if __name__ == "__main__":
    unittest.main()
