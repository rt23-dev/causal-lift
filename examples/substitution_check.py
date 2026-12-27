"""
Does the SKU holdout still give the right answer when shoppers switch products?

    python examples/substitution_check.py

Pausing ads on a SKU costs it 15% of its revenue. Part of that is not lost to
the brand: shoppers buy a sibling in the same family, or a product in another
family. Every row pauses 9 of 30 SKUs and has a known true return on ad spend.
"""

import os
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

import causal_lift as cl

N_FAMILIES, FAMILY_SIZE, PRE_WEEKS, TEST_WEEKS = 10, 3, 26, 4
DATES = pd.date_range("2025-01-06", periods=PRE_WEEKS + TEST_WEEKS, freq="W-MON")
FAMILY = np.repeat(np.arange(N_FAMILIES), FAMILY_SIZE)
SKUS = np.array([f"F{f}-S{i % FAMILY_SIZE}" for i, f in enumerate(FAMILY)])


def make_revenue(seed: int) -> np.ndarray:
    """Weeks x SKUs: brand-wide, family-wide and SKU-level noise, some of it lingering."""
    rng = np.random.default_rng(seed)
    n_weeks, n_skus = len(DATES), len(SKUS)
    family_drift = np.zeros((n_weeks, N_FAMILIES))
    for t in range(1, n_weeks):
        family_drift[t] = 0.7 * family_drift[t - 1] + rng.normal(0, 0.015, N_FAMILIES)
    log_noise = (
        rng.normal(0, 0.03, (n_weeks, 1))
        + family_drift[:, FAMILY]
        + rng.normal(0, 0.04, (n_weeks, n_skus))
    )
    return rng.uniform(20_000, 80_000, n_skus) * np.exp(log_noise)


def pause_ads(
    revenue: np.ndarray, paused: np.ndarray, effect: float, to_siblings: float, to_others: float
) -> tuple[np.ndarray, float]:
    """Return revenue with ads off for `paused` SKUs, and the sales those SKUs lost."""
    result = revenue.copy()
    test = slice(PRE_WEEKS, None)
    sizes = revenue[:PRE_WEEKS].mean(axis=0)
    lost = revenue[test] * paused * effect
    result[test] -= lost
    for sku in np.flatnonzero(paused):
        siblings = (FAMILY == FAMILY[sku]) & (np.arange(len(SKUS)) != sku)
        others = FAMILY != FAMILY[sku]
        for group, share in ((siblings, to_siblings), (others, to_others)):
            result[test] += share * np.outer(lost[:, sku], group * sizes / sizes[group].sum())
    return result, float(lost.sum())


def to_frame(revenue: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({
        "date": np.repeat(DATES, len(SKUS)),
        "sku": np.tile(SKUS, len(DATES)),
        "family": np.tile([f"F{f}" for f in FAMILY], len(DATES)),
        "revenue": revenue.ravel(),
    })


def run_market(seed: int, scenarios: list[tuple[float, float, float]]) -> np.ndarray:
    """
    Design a SKU-level and a family-level test for one market, then run every
    scenario through both. A scenario is (effect, share to siblings, share to
    other families). Returns scenario x design x (reported iROAS, CI covers
    truth, significant, minimum detectable effect).
    """
    revenue = make_revenue(seed)
    baseline = to_frame(revenue)
    baseline = baseline[baseline["date"] < DATES[PRE_WEEKS]]
    designs = [
        (cl.design_geo_holdout(
            baseline, n_treated=9, geo_column="sku", assignment="random", seed=seed
        ), None),
        (cl.design_geo_holdout(
            baseline, n_treated=3, geo_column="sku", family_column="family", seed=seed
        ), "family"),
    ]
    rows = []
    for effect, to_siblings, to_others in scenarios:
        true_lift = -effect * (1 - to_siblings - to_others)
        for design, family_column in designs:
            paused = np.isin(SKUS, design.treated_geos)
            after, lost = pause_ads(revenue, paused, effect, to_siblings, to_others)
            result = cl.analyze_geo_holdout(
                to_frame(after),
                treated_geos=design.treated_geos,
                pre_period_end=DATES[PRE_WEEKS - 1],
                post_period_start=DATES[PRE_WEEKS],
                spend_change=-(lost or 1.0),  # each ad dollar earns the paused SKUs $1.00
                geo_column="sku",
                family_column=family_column,
            )
            lo, hi = result.confidence_interval
            rows.append((result.implied_iroas, lo <= true_lift <= hi, result.is_significant,
                         design.minimum_detectable_effect))
    return np.array(rows, dtype=float).reshape(len(scenarios), 2, 4)


SCENARIOS = {  # effect of pausing, share to siblings, share to other families
    "no switching": (0.15, 0.0, 0.0),
    "25% to siblings": (0.15, 0.25, 0.0),
    "50% to siblings": (0.15, 0.50, 0.0),
    "40% siblings, 10% others": (0.15, 0.40, 0.10),
    "50% others (bad families)": (0.15, 0.0, 0.50),
    "ads do nothing": (0.0, 0.0, 0.0),
}


def main(n_sims: int = 400) -> None:
    run = partial(run_market, scenarios=list(SCENARIOS.values()))
    with ProcessPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) // 2))) as pool:
        means = np.mean(list(pool.map(run, range(n_sims), chunksize=5)), axis=0)

    print(f"{n_sims} simulated markets\n")
    print(f"{'lost sales that switch':<27}{'design':<9}{'true':>6}{'reported':>10}"
          f"{'CI covers truth':>17}{'significant':>13}")
    for (label, (effect, siblings, others)), by_design in zip(SCENARIOS.items(), means):
        for name, (iroas, covered, found, _) in zip(("SKU", "family"), by_design):
            returns = (f"{1 - siblings - others:>6.2f}{iroas:>10.2f}" if effect
                       else f"{'-':>6}{'-':>10}")
            print(f"{label:<27}{name:<9}{returns}{covered:>17.0%}{found:>13.0%}")
    print(f"\nAverage minimum detectable effect: SKU {means[0, 0, 3]:.1%}, "
          f"family {means[0, 1, 3]:.1%}")
    print("'ads do nothing' should be significant about 5% of the time.")


if __name__ == "__main__":
    main()
