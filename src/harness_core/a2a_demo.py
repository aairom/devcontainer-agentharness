"""Specialist agent served by the Lab 5 provider process.

The provider's supervisor YAML points at ``harness_core.a2a_demo.sales_agent`` (``import_from``), so the provider
needs no tool registry and no network: its tools are the in-memory ``demo_tools``. Importing this module builds the
agent from the process environment, which is why it is only imported by the provider process, never by tests that
do not need it.
"""
from __future__ import annotations

from .config import load_settings
from .cuga_factory import build_agent
from .demo_tools import get_account_revenue
from .lab_support import ISOLATED_POLICIES

sales_agent = build_agent(
    load_settings(),
    tools=[get_account_revenue],
    execution_mode="function_calling",
    **ISOLATED_POLICIES,
)
