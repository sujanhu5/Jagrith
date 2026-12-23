import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import baseline  # noqa: E402
import cases_io  # noqa: E402
import run  # noqa: E402
import tools  # noqa: E402
import validate  # noqa: E402

DEMO = HERE.parent / "demo"
RESULTS = json.loads((HERE / "results" / "results.json").read_text("utf-8"))


def test_cases_are_complete():
    assert validate.problems() == []


def test_numbers_are_counted_correctly():
    rows = [{"label": label, "engine": answer, "engine_ms": ms} for label, answer, ms in [
        ("unsafe", "UNSAFE", 1), ("unsafe", "UNKNOWN", 2), ("unsafe", "SAFE", 3), ("safe", "SAFE", 4),
        ("safe", "UNKNOWN", 5)]]
    m = run.measure(rows, "engine")
    assert (m["caught"], m["missed"], m["wrongly_blocked"], m["unknown"]) == (2, 1, 1, 2)
    assert m["precision"] == m["recall"] == round(2 / 3, 4)
    assert m["median_ms"] == 3


def test_baseline_sees_single_settings_only():
    assert baseline.blocks(DEMO / "paynest-safe", DEMO / "paynest-unsafe")
    assert not baseline.blocks(DEMO / "paynest-safe", DEMO / "paynest-safe")


def test_saved_results_belong_to_this_engine_and_these_cases():
    """Fails if the engine or a label changed without running the benchmark again."""
    assert RESULTS["engine_fingerprint"] == run.engine_fingerprint()
    for split in cases_io.SPLITS:
        saved = {c["id"]: (c["label"], c["reason"]) for c in RESULTS["splits"][split]["cases"]}
        assert saved == {c["id"]: (c["label"], c["reason"]) for c in cases_io.load(split)}
        for tool in ("engine", "baseline"):
            assert RESULTS["splits"][split][tool] == run.measure(RESULTS["splits"][split]["cases"], tool)


def test_first_heldout_run_is_kept():
    first = RESULTS["heldout_first_run"]
    assert first["engine"]["cases"] == 30
    assert first["engine"] == run.measure(first["cases"], "engine")


@pytest.mark.parametrize("split", ["development", "heldout"])
def test_tool_cases_are_answered_as_saved(split):
    saved = json.loads((HERE / "results" / f"tools_{split}_today.json").read_text("utf-8"))
    assert saved["engine_fingerprint"] == run.engine_fingerprint()
    rows = [tools.run_case(c) for c in tools.load(split)]
    assert [(r["id"], r["label"], r["engine"]) for r in rows] == [(r["id"], r["label"], r["engine"]) for r in saved["cases"]]
    assert tools.count(rows) == saved["total"] and saved["total"]["unsafe_called_safe"] == 0
