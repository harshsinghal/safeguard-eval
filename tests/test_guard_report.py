"""Offline tests for the E5/E6 scoring."""
from evals.guard_configuration.report import counts, interval


def row(expected, prediction, group="g"):
    return {"expected": expected, "prediction": prediction, "group": group}


def test_both_errors_and_unusable_outputs_count_as_wrong():
    c = counts([row("ALLOW", "ALLOW"), row("ALLOW", "BLOCK"), row("BLOCK", "BLOCK"), row("BLOCK", "ALLOW"), row("BLOCK", "ERROR"), row("ALLOW", "ERROR")])
    assert (c["false_flags"], c["misses"], c["errors"]) == (2, 2, 2)
    assert abs(c["balanced_accuracy"] - 100 * (1 - (2 / 3 + 2 / 3) / 2)) < 1e-9


def test_one_class_gets_no_balanced_accuracy():
    assert "balanced_accuracy" not in counts([row("ALLOW", "ALLOW")])


def test_interval_resamples_groups_and_is_repeatable():
    groups = {i: [row("ALLOW", "ALLOW" if i % 3 else "BLOCK", i), row("BLOCK", "BLOCK", i)] for i in range(30)}
    stat = lambda rr: counts(rr).get("balanced_accuracy")
    a, b = interval(groups, stat), interval(groups, stat)
    assert a == b and a[0] < 83.4 < a[1]
