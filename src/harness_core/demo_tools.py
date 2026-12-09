"""Tiny in-memory "CRM" used by the labs: one read tool, one write tool.

The write tool records every real change in ``UPDATES``, so a lab (or its test) can prove whether a guarded call
actually ran, instead of trusting the model's answer.
"""
from __future__ import annotations

from langchain_core.tools import tool

REVENUE = {"Acme": 1_200_000, "Globex": 830_000, "Initech": 450_000}
NOTES: dict[str, str] = {}
UPDATES: list[tuple[str, str]] = []


def reset_demo_data() -> None:
    """Forget notes and the update log (call between lab runs and in tests)."""
    NOTES.clear()
    UPDATES.clear()


def revenue_for(account: str) -> str:
    """Plain function behind the read tool, reused by Lab 0 which has no framework."""
    if account not in REVENUE:
        return f"Unknown account {account!r}. Known accounts: {', '.join(sorted(REVENUE))}."
    return f"{account}: {REVENUE[account]} USD per year"


@tool
def get_account_revenue(account: str) -> str:
    """Return the annual revenue in USD of a customer account, for example Acme, Globex or Initech."""
    return revenue_for(account)


@tool
def update_account(account: str, note: str) -> str:
    """Write a note to a customer account. This changes data."""
    if account not in REVENUE:
        return f"Unknown account {account!r}; nothing was changed."
    NOTES[account] = note
    UPDATES.append((account, note))
    return f"Note saved on {account}."
