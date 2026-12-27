"""
How often does the holdout analysis find lift that is not there?

    python examples/placebo_check.py                  # simulated scenarios
    python examples/placebo_check.py revenue.csv      # your data: geo,date,revenue
"""

import sys

import numpy as np
import pandas as pd

from causal_lift import placebo_test


def simulate(persistence: float, seed: int, n_geos: int = 12, n_weeks: int = 52) -> pd.DataFrame:
    """Geos share a trend. Each also drifts: 0 = independent weekly noise,
    near 1 = a shift that lingers for weeks. No treatment is ever applied."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2025-01-06", periods=n_weeks, freq="W-MON")
    trend = 100_000 + 500 * np.arange(n_weeks) + rng.normal(0, 5_000, n_weeks)
    frames = []
    for g in range(n_geos):
        shocks = rng.normal(0, 0.03, n_weeks)
        drift = np.zeros(n_weeks)
        drift[0] = shocks[0] / np.sqrt(1 - persistence**2)
        for t in range(1, n_weeks):
            drift[t] = persistence * drift[t - 1] + shocks[t]
        revenue = trend * rng.uniform(0.6, 1.4) * (1 + drift)
        frames.append(pd.DataFrame({"geo": f"DMA_{g:02d}", "date": dates, "revenue": revenue}))
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    if len(sys.argv) > 1:
        print(placebo_test(pd.read_csv(sys.argv[1])).summary())
        return
    print("False positives when nothing was changed (target: 5%)\n")
    print(f"{'geo noise':<28}{'4 weeks':>9}{'8 weeks':>9}{'12 weeks':>10}")
    for label, persistence in (("independent week to week", 0.0),
                               ("somewhat persistent", 0.5),
                               ("strongly persistent", 0.9)):
        cells = []
        for weeks in (4, 8, 12):
            # Average over several simulated markets so one draw cannot mislead.
            rates = [
                placebo_test(simulate(persistence, seed), duration_weeks=weeks,
                             n_trials=100, seed=seed).false_positive_rate
                for seed in range(5)
            ]
            cells.append(np.mean(rates))
        print(f"{label:<28}{cells[0]:>9.0%}{cells[1]:>9.0%}{cells[2]:>10.0%}")


if __name__ == "__main__":
    main()
