"""Optional AI wording. Switched off unless you set MONEYPATH_AI_PROVIDER.

The value names a class of yours as "module:Class" with a method explain(route: dict) -> str.
The provider gets a copy of a finished result and its text goes in a separate field, so it can
never change a decision, a route or an exit code. MoneyPath ships no provider.
"""
from __future__ import annotations

import copy
import importlib
import os
from typing import Protocol


class Explainer(Protocol):
    def explain(self, route: dict) -> str: ...


def load_provider() -> Explainer | None:
    name = os.environ.get("MONEYPATH_AI_PROVIDER", "").strip()
    if not name:
        return None
    module, _, cls = name.partition(":")
    return getattr(importlib.import_module(module), cls)()


def add_wording(report: dict, provider: Explainer | None) -> dict:
    """Returns the report with extra text. Everything else stays exactly the same."""
    if provider is None:
        return report
    out = copy.deepcopy(report)
    for key in ("routes", "new_routes", "existing_routes"):
        for index, route in enumerate(report.get(key, [])):
            try:
                text = str(provider.explain(copy.deepcopy(route)))[:2000]
            except Exception as error:  # an explainer must never break a check
                text = f"(AI explanation failed: {error.__class__.__name__})"
            out[key][index]["ai_explanation"] = text
    return out
