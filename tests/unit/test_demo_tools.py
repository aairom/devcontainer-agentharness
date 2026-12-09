import unittest

from harness_core import demo_tools


class DemoToolsTest(unittest.TestCase):
    def setUp(self):
        demo_tools.reset_demo_data()

    def tearDown(self):
        demo_tools.reset_demo_data()

    def test_revenue_for_known_and_unknown_account(self):
        self.assertEqual(demo_tools.revenue_for("Acme"), "Acme: 1200000 USD per year")
        unknown = demo_tools.revenue_for("Nope")
        self.assertIn("Unknown account", unknown)
        self.assertIn("Acme", unknown)

    def test_read_tool_wraps_the_plain_function(self):
        self.assertEqual(demo_tools.get_account_revenue.invoke({"account": "Globex"}), demo_tools.revenue_for("Globex"))
        self.assertEqual(demo_tools.get_account_revenue.name, "get_account_revenue")

    def test_write_tool_logs_the_real_change(self):
        result = demo_tools.update_account.invoke({"account": "Acme", "note": "renewal"})
        self.assertEqual(result, "Note saved on Acme.")
        self.assertEqual(demo_tools.UPDATES, [("Acme", "renewal")])
        self.assertEqual(demo_tools.NOTES["Acme"], "renewal")

    def test_write_tool_ignores_unknown_account(self):
        result = demo_tools.update_account.invoke({"account": "Nope", "note": "x"})
        self.assertIn("nothing was changed", result)
        self.assertEqual(demo_tools.UPDATES, [])

    def test_reset_clears_state(self):
        demo_tools.update_account.invoke({"account": "Acme", "note": "x"})
        demo_tools.reset_demo_data()
        self.assertEqual((demo_tools.UPDATES, demo_tools.NOTES), ([], {}))


if __name__ == "__main__":
    unittest.main()
