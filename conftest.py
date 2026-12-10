"""Test-wide fixtures.

The offline tests start fake model servers on 127.0.0.1 and expect ``in_container()`` to be False, because a
loopback URL is a reachable server on a host. Inside the dev container the same call is True and the project
refuses loopback URLs on purpose ("which is this container"), so those tests would stop on that message.

The fixture sets ``HARNESS_ASSUME_HOST=1`` for every test. A test that checks the container behaviour patches
``in_container`` to True itself (``mock.patch.object(module, "in_container", return_value=True)``), which wins.
"""
import pytest


@pytest.fixture(autouse=True)
def _tests_run_as_if_on_a_host(monkeypatch):
    monkeypatch.setenv("HARNESS_ASSUME_HOST", "1")
