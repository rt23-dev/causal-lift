"""
Placebo (A/A) check for the geo holdout analysis.

Run fake experiments on revenue where nothing was changed: choose treated geos
and a test window, then call :func:`analyze_geo_holdout` as if it had been a
real test.  Every significant result is a false positive, so the share of them
should be close to ``significance_level``.  If it is much higher, p-values and
confidence intervals from this data cannot be taken at face value.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from causal_lift.experiments import _select_treated_geos, analyze_geo_holdout


@dataclass
class PlaceboResult:
    """Output of :func:`placebo_test`."""

    trials: pd.DataFrame          # one row per fake experiment
    false_positive_rate: float    # share of trials with a significant result
    rate_interval: list[float]    # rough 95% interval on that share
    significance_level: float
    lift_threshold: float         # |lift| exceeded by chance in only alpha of trials

    def summary(self) -> str:
        lo, hi = self.rate_interval
        verdicts = self.trials["verdict"].value_counts()
        if lo > self.significance_level:
            reading = "Too many false alarms: do not trust p-values on this data."
        elif hi < self.significance_level:
            reading = "Fewer false alarms than expected: the test is conservative here."
        else:
            reading = "Consistent with the nominal level, given this many trials."
        return "\n".join([
            "Placebo (A/A) check",
            "=" * 50,
            f"Fake experiments:    {len(self.trials)}",
            f"False positive rate: {self.false_positive_rate:.0%} "
            f"(rough 95% interval {lo:.0%} to {hi:.0%})",
            f"Expected rate:       {self.significance_level:.0%}",
            "Verdicts:            " + ", ".join(f"{k} {v}" for k, v in verdicts.items()),
            f"Chance-level lift:   a real test should beat ±{self.lift_threshold:.1%}",
            "",
            reading,
            "Trials reuse the same weeks, so the true uncertainty is wider than shown.",
        ])


def _wilson_interval(successes: int, n: int, z: float = 1.96) -> list[float]:
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return [float(max(0.0, centre - half)), float(min(1.0, centre + half))]


def placebo_test(
    revenue: pd.DataFrame,
    *,
    n_treated: int = 3,
    duration_weeks: int = 4,
    min_pre_periods: int = 12,
    n_trials: int = 200,
    selection: str = "random",
    geo_column: str = "geo",
    date_column: str = "date",
    revenue_column: str = "revenue",
    significance_level: float = 0.05,
    seed: int = 0,
) -> PlaceboResult:
    """
    Measure how often the holdout analysis reports lift when there is none.

    Parameters
    ----------
    revenue : DataFrame
        Long-format ``geo, date, revenue`` from a period with **no experiment**.
    n_treated, duration_weeks : int
        Shape of the experiment you plan to run.  ``duration_weeks`` counts
        periods (distinct dates), so use weekly data.
    min_pre_periods : int
        Fewest baseline periods before a fake test window.
    n_trials : int
        Number of fake experiments.
    selection : {"random", "design"}
        ``"random"`` picks treated geos at random for each trial.  ``"design"``
        picks them as :func:`design_geo_holdout` would, using only data before
        the window, so trials differ by window alone.
    """
    if selection not in ("random", "design"):
        raise ValueError("selection must be 'random' or 'design'.")

    df = revenue.copy()
    df[date_column] = pd.to_datetime(df[date_column])
    geos = sorted(df[geo_column].unique())
    dates = sorted(df[date_column].unique())

    if not 0 < n_treated < len(geos):
        raise ValueError(f"n_treated must be between 1 and {len(geos) - 1}.")
    starts = np.arange(min_pre_periods, len(dates) - duration_weeks + 1)
    if duration_weeks < 2 or min_pre_periods < 1 or len(starts) == 0:
        raise ValueError(
            "Need duration_weeks >= 2 and at least "
            f"min_pre_periods + duration_weeks periods; got {len(dates)}."
        )

    rng = np.random.default_rng(seed)
    if selection == "design":
        # One trial per window: repeating a window would repeat the same test.
        chosen = rng.permutation(starts)[:n_trials]
    else:
        chosen = rng.choice(starts, size=n_trials, replace=True)

    rows = []
    for start in chosen:
        window_start, window_end = dates[start], dates[start + duration_weeks - 1]
        data = df[df[date_column] <= window_end]
        if selection == "design":
            wide = data[data[date_column] < window_start].pivot_table(
                index=date_column, columns=geo_column, values=revenue_column, aggfunc="sum"
            ).fillna(0)
            treated, _ = _select_treated_geos(wide, n_treated)
        else:
            treated = [geos[i] for i in rng.choice(len(geos), size=n_treated, replace=False)]

        result = analyze_geo_holdout(
            data,
            treated_geos=treated,
            pre_period_end=dates[start - 1],
            post_period_start=window_start,
            geo_column=geo_column,
            date_column=date_column,
            revenue_column=revenue_column,
            significance_level=significance_level,
        )
        rows.append({
            "window_start": pd.Timestamp(window_start),
            "treated_geos": ",".join(map(str, treated)),
            "lift": result.measured_lift_pct,
            "p_value": result.p_value,
            "significant": result.is_significant,
            "verdict": result.verdict,
        })

    trials = pd.DataFrame(rows)
    hits = int(trials["significant"].sum())
    return PlaceboResult(
        trials=trials,
        false_positive_rate=hits / len(trials),
        rate_interval=_wilson_interval(hits, len(trials)),
        significance_level=significance_level,
        lift_threshold=float(trials["lift"].abs().quantile(1 - significance_level)),
    )
