"""
End-to-end SKU-level holdout for a CPG brand on Amazon Ads.

Scenario
--------
RidgeBev is a $120M-revenue functional-beverage brand spending $2.4M/year
on Amazon Sponsored Products across 12 SKUs. The Brand Manager suspects
the top 3 SKUs are over-credited by Amazon's 7-day attribution and the
mid-volume SKUs are doing real incremental work.

The product layer:

1.  **Pre-experiment design.**  Given weekly revenue history for 12 ASINs in
    6 product families, draw 2 families at random to pause for 4 weeks and
    keep the other 4 running.  Whole families are paused because a shopper
    who stops seeing the vanilla protein ad may buy chocolate instead.
    Report the lift this experiment can credibly detect.

2.  **Post-experiment analysis.**  Given actual revenue per ASIN over the
    treated window, compute the causal lift and the implied iROAS on the
    paused spend.  Output a CMO-ready memo.

Run::

    python examples/amazon_sku_holdout.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import causal_lift as cl

# ── Synthetic CPG SKU baseline ────────────────────────────────────────────────

ASIN_PORTFOLIO = [
    "B0A1ENERGY-LMN",   # flagship energy, lemon
    "B0A2ENERGY-CHRY",  # flagship energy, cherry
    "B0B1HYDRATE-ORG",  # hydration mix, original
    "B0B2HYDRATE-RPB",  # hydration mix, raspberry
    "B0C1PROTEIN-VAN",  # protein shake, vanilla
    "B0C2PROTEIN-CHC",  # protein shake, chocolate
    "B0D1KETO-MCT",     # MCT oil
    "B0D2KETO-CAPS",    # MCT capsules
    "B0E1BCAA-WTRM",    # BCAAs, watermelon
    "B0E2BCAA-BBRY",    # BCAAs, blueberry
    "B0F1GREENS-MINT",  # greens powder, mint
    "B0F2GREENS-BRRY",  # greens powder, berry
]


def family(asin: str) -> str:
    """'B0C1PROTEIN-VAN' -> 'PROTEIN'. Use your own product categories here."""
    return asin[4:].split("-")[0]


def make_ridgebev_baseline(seed: int = 19) -> pd.DataFrame:
    """16 weeks of weekly revenue across 12 ASINs."""
    rng = np.random.default_rng(seed)
    n_weeks = 16
    dates = pd.date_range("2025-01-06", periods=n_weeks, freq="W-MON")
    # Category-wide demand wobble (Amazon's weekly seasonality + promo cycles)
    common_trend = 60_000 + np.arange(n_weeks) * 800 + rng.normal(0, 3_000, n_weeks)

    rows = []
    for asin in ASIN_PORTFOLIO:
        size = rng.uniform(0.4, 1.3)
        noise = rng.normal(0, 2_500, n_weeks)
        rev = (common_trend * size + noise).clip(8_000, None)
        for i, d in enumerate(dates):
            rows.append({"asin": asin, "family": family(asin), "date": d,
                         "revenue": float(rev[i])})
    return pd.DataFrame(rows)


def add_post_period(
    baseline: pd.DataFrame,
    treated_skus: list[str],
    duration_weeks: int = 4,
    ad_effect: float = 0.20,         # a paused ASIN loses 20% of its sales...
    switch_share: float = 0.40,      # ...but 40% of that goes to its sibling
    seed: int = 23,
) -> pd.DataFrame:
    """
    Append a post-period where treated ASINs got their Amazon ads paused.

    Each paused ASIN loses sales, and part of what it loses is picked up by
    the sibling in its family.  The brand's net loss is therefore
    ``ad_effect * (1 - switch_share)`` = 12% of treated revenue.
    """
    rng = np.random.default_rng(seed)
    last_date = baseline["date"].max()
    post_dates = pd.date_range(
        last_date + pd.Timedelta(weeks=1), periods=duration_weeks, freq="W-MON"
    )
    recent = baseline[baseline["date"] > last_date - pd.Timedelta(weeks=4)]
    recent_per_sku = recent.groupby("asin")["revenue"].mean()

    rows = []
    for d in post_dates:
        with_ads = {
            asin: base * 1.03 * (1 + rng.normal(0, 0.04)) for asin, base in recent_per_sku.items()
        }
        sales = dict(with_ads)
        for asin in treated_skus:
            lost = with_ads[asin] * ad_effect
            sibling = next(a for a in with_ads if family(a) == family(asin) and a != asin)
            sales[asin] -= lost
            sales[sibling] += lost * switch_share
        rows += [
            {"asin": a, "family": family(a), "date": d, "revenue": float(rev)}
            for a, rev in sales.items()
        ]

    post = pd.DataFrame(rows)
    return pd.concat([baseline, post], ignore_index=True)


# ── The workflow ─────────────────────────────────────────────────────────────


def main() -> None:
    print("=" * 78)
    print(" RidgeBev — Amazon Sponsored Products SKU holdout")
    print("=" * 78)
    print()
    print("Question: are our Amazon ads really incremental, or is Amazon's 7-day")
    print("attribution crediting paid ads for sales we'd have made anyway?")
    print()

    baseline = make_ridgebev_baseline()
    print(f"Baseline:  {baseline['asin'].nunique()} ASINs x "
          f"{baseline['date'].nunique()} weeks of organic-revenue history")
    print()

    # ── STEP 1: pre-experiment design ─────────────────────────────────────────
    print("STEP 1 -- Pre-experiment design")
    print("-" * 78)
    print("Pause Amazon Sponsored Products for 2 of 6 product families for 4 weeks.")
    print("Measure the revenue drop relative to the 4 families that keep advertising.")
    print()

    # The geo-holdout machinery generalises to ASINs by passing the ASIN column
    # as the "geo" unit. The families are drawn at random; the seed makes the
    # draw reproducible.
    design = cl.design_geo_holdout(
        baseline,
        n_treated=2,
        duration_weeks=4,
        expected_lift_pct=0.12,    # we expect a ~12% net revenue change
        significance_level=0.05,
        geo_column="asin",
        family_column="family",
        seed=1,
    )
    print(design.summary())
    print()

    # ── STEP 2: run the experiment (simulated) ────────────────────────────────
    print()
    print("STEP 2 -- Experiment runs (simulated here)")
    print("-" * 78)
    print(f"Treated ASINs pause Amazon spend for {4} weeks.")
    print("Baked in: each paused ASIN loses 20% of sales, and 40% of that goes to its")
    print("sibling, so the brand's true net loss is 12%.")
    print("Spend savings during pause: $120,000 ($30K/wk x 4 wks).")
    print()
    experiment = add_post_period(
        baseline,
        treated_skus=design.treated_geos,
        duration_weeks=4,
    )

    # ── STEP 3: post-experiment analysis ──────────────────────────────────────
    print()
    print("STEP 3 -- Post-experiment analysis")
    print("-" * 78)
    pre_end = baseline["date"].max().strftime("%Y-%m-%d")
    post_start = (baseline["date"].max() + pd.Timedelta(weeks=1)).strftime("%Y-%m-%d")

    result = cl.analyze_geo_holdout(
        experiment,
        treated_geos=design.treated_geos,
        pre_period_end=pre_end,
        post_period_start=post_start,
        spend_change=-120_000,    # net change is NEGATIVE: we paused spend
        geo_column="asin",
        family_column="family",
    )
    print(result.summary())
    print()

    # ── Verdict for the Brand Manager ─────────────────────────────────────────
    print()
    print("=" * 78)
    print(" Recommendation to the Brand Manager")
    print("=" * 78)

    measured_drop = -result.measured_lift_pct
    if result.verdict in ("LIFT_DETECTED", "NEGATIVE_LIFT"):
        if measured_drop > 0:
            print(f"[YES] Pausing ads on the treated families dropped revenue by {measured_drop:.1%}.")
            print("      Amazon Sponsored Products IS causally incremental here, net of switching.")
            if result.implied_iroas:
                print(f"      Implied iROAS on paused spend: {result.implied_iroas:.2f}x.")
        else:
            print(f"[?]   Treated ASINs actually grew {measured_drop * -1:+.1%}.")
            print("      Paid spend on these SKUs may have been over-credited by Amazon.")
            print("      Reallocate budget toward higher-performing ASINs.")
    elif result.verdict == "NO_EFFECT":
        print("[?]   No measurable effect from pausing ads.")
        print("      The treated ASINs were probably over-attributed by Amazon's 7-day window.")
        print("      Cut ad spend on these SKUs and watch revenue (it won't move).")
    else:
        print(f"[?]   Verdict: {result.verdict}.")
        print("      Estimate too imprecise. Run longer or with more SKUs in the test.")
    print()
    print("(Next test: draw a new random set of families and repeat.)")


if __name__ == "__main__":
    main()
