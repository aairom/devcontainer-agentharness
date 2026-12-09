"""harness_core.llm_client against harness_core.fake_llm (real HTTP on localhost, no external network)."""
import socket
import unittest

from harness_core.fake_llm import FakeLLM, failure, text, tool_call
from harness_core.llm_client import ChatClient, LLMError


class ChatClientTest(unittest.TestCase):
    def test_list_models_and_plain_chat(self):
        with FakeLLM([text("hello")], models=["m1", "m2"]) as fake:
            c = ChatClient(fake.base_url, "k", "m1")
            self.assertEqual(c.list_models(), ["m1", "m2"])
            reply = c.chat([{"role": "user", "content": "hi"}])
            self.assertEqual(reply.content, "hello")
            self.assertEqual(reply.finish_reason, "stop")
            self.assertEqual(reply.usage["total_tokens"], 5)
            self.assertEqual(fake.requests[-1]["_authorization"], "Bearer k")
            self.assertEqual(fake.requests[-1]["model"], "m1")

    def test_scripted_tool_call_round_trip(self):
        tools = [{"type": "function", "function": {"name": "add", "parameters": {"type": "object"}}}]
        with FakeLLM([tool_call("add", a=1, b=2), text("3")]) as fake:
            c = ChatClient(fake.base_url, model="m")
            first = c.chat([{"role": "user", "content": "1+2"}], tools=tools)
            self.assertEqual(first.finish_reason, "tool_calls")
            self.assertEqual(first.tool_calls[0]["function"]["name"], "add")
            self.assertEqual(first.tool_call_args(), {"a": 1, "b": 2})
            self.assertEqual(fake.requests[0]["tools"], tools)
            self.assertEqual(c.chat([{"role": "user", "content": "x"}]).content, "3")

    def test_http_error_becomes_llmerror_with_status(self):
        with FakeLLM([failure(500)]) as fake:
            with self.assertRaises(LLMError) as cm:
                ChatClient(fake.base_url, model="m").ping()
            self.assertIn("HTTP 500", str(cm.exception))

    def test_ping_sends_one_token_request(self):
        with FakeLLM() as fake:
            ChatClient(fake.base_url, model="m").ping()
            self.assertEqual(fake.requests[0]["max_tokens"], 1)

    def test_connection_refused_becomes_llmerror(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(LLMError):
            ChatClient(f"http://127.0.0.1:{port}/v1", timeout=2).list_models()

    def test_empty_base_url_rejected(self):
        with self.assertRaises(LLMError):
            ChatClient("")


if __name__ == "__main__":
    unittest.main()
