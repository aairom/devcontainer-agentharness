"""harness_core.backend: provider Protocol, registry and importlib loading."""
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from harness_core.backend import (
    BackendProvider,
    ProviderNotFound,
    load_provider,
    register_provider,
    unregister_provider,
)


class GoodProvider:
    def env_defaults(self):
        return {"AGENT_SETTING_CONFIG": "settings.openai.toml"}

    def check(self, settings):
        return []

    def describe(self):
        return "good"


class BackendTest(unittest.TestCase):
    def tearDown(self):
        unregister_provider("local")

    def test_protocol_is_runtime_checkable(self):
        self.assertIsInstance(GoodProvider(), BackendProvider)
        self.assertNotIsInstance(object(), BackendProvider)

    def test_registry_wins_over_import(self):
        register_provider("local", GoodProvider)
        self.assertEqual(load_provider("local").describe(), "good")

    def test_unknown_profile(self):
        with self.assertRaises(ProviderNotFound):
            load_provider("nope")

    def test_missing_scenario_module_is_reported_not_crashing(self):
        # Until ST-5 the scenario provider modules do not exist: must be a clear ProviderNotFound.
        # Scenario providers exist since ST-5, so simulate a missing module: a finder that hides one provider.
        import importlib.abc

        class Hide(importlib.abc.MetaPathFinder):
            def find_spec(self, name, path, target=None):
                if name == "scenarios.hosted.provider":
                    raise ModuleNotFoundError(name=name)

        saved = sys.modules.pop("scenarios.hosted.provider", None)
        sys.meta_path.insert(0, Hide())
        try:
            with self.assertRaises(ProviderNotFound) as cm:
                load_provider("hosted")
            self.assertIn("scenarios.hosted.provider", str(cm.exception))
        finally:
            sys.meta_path.pop(0)
            if saved is not None:
                sys.modules["scenarios.hosted.provider"] = saved

    def test_unimportable_scenarios_package_is_provider_not_found(self):
        saved = {k: v for k, v in sys.modules.items() if k == "scenarios" or k.startswith("scenarios.")}
        for k in saved:
            del sys.modules[k]
        real_path = sys.path[:]
        sys.path[:] = [p for p in sys.path if not (Path(p) / "scenarios").is_dir()]
        try:
            with self.assertRaises(ProviderNotFound):
                load_provider("local")
        finally:
            sys.path[:] = real_path
            sys.modules.update(saved)

    def test_loads_provider_from_module_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            pkg = Path(d) / "scenarios" / "watsonx"
            pkg.mkdir(parents=True)
            (pkg.parent / "__init__.py").write_text("")
            (pkg / "__init__.py").write_text("")
            (pkg / "provider.py").write_text(textwrap.dedent("""
                class Provider:
                    def env_defaults(self): return {}
                    def check(self, settings): return ["x"]
                    def describe(self): return "wx"
            """))
            saved = {k: v for k, v in sys.modules.items() if k == "scenarios" or k.startswith("scenarios.")}
            for k in saved:
                del sys.modules[k]
            sys.path.insert(0, d)
            try:
                self.assertEqual(load_provider("watsonx").describe(), "wx")
            finally:
                sys.path.remove(d)
                for k in [k for k in sys.modules if k == "scenarios" or k.startswith("scenarios.")]:
                    del sys.modules[k]
                sys.modules.update(saved)


if __name__ == "__main__":
    unittest.main()
