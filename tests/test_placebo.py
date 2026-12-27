"""Tests for the placebo (A/A) check."""

import pandas as pd
import pytest

from causal_lift import placebo_test
from tests.test_experiments import _make_baseline


def _run(data, **kwargs):
    options = dict(n_treated=3, duration_weeks=4, n_trials=20)
    options.update(kwargs)
    return placebo_test(data, **options)


def test_reports_rate_matching_its_trials():
    result = _run(_make_baseline())
    assert len(result.trials) == 20
    assert result.false_positive_rate == result.trials["significant"].mean()
    lo, hi = result.rate_interval
    assert lo <= result.false_positive_rate <= hi
    assert "False positive rate" in result.summary()


def test_is_deterministic_for_a_seed():
    data = _make_baseline()
    pd.testing.assert_frame_equal(_run(data).trials, _run(data).trials)


def test_every_window_has_enough_history_and_full_length():
    data = _make_baseline(n_weeks=26)
    dates = sorted(data["date"].unique())
    starts = _run(data, min_pre_periods=15, n_trials=50).trials["window_start"]
    assert starts.min() >= dates[15]
    assert starts.max() <= dates[-4]


def test_design_selection_uses_one_trial_per_window():
    result = _run(_make_baseline(n_weeks=20), selection="design", n_trials=200)
    assert result.trials["window_start"].is_unique
    assert len(result.trials) == 20 - 12 - 4 + 1


def test_rejects_too_little_data():
    with pytest.raises(ValueError, match="periods"):
        _run(_make_baseline(n_weeks=10))


def test_rejects_unknown_selection():
    with pytest.raises(ValueError, match="selection"):
        _run(_make_baseline(), selection="best")


def test_accepts_integer_geo_ids():
    data = _make_baseline()
    data["geo"] = data["geo"].str[-2:].astype(int)
    assert len(_run(data).trials) == 20
