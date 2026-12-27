"""
Geo holdout experiment design and analysis — the product layer.

This is the piece that turns ``causal-lift`` from a passive measurement
library into an active experimentation tool.  It answers two questions
brands actually pay for:

1.  **Pre-experiment.**  *Given my baseline revenue across DMAs, which
    geos should I treat, which should be controls, how long should the
    test run, and what lift can I credibly detect?*

2.  **Post-experiment.**  *Given the actual treated/control results,
    what was the causal lift?  Does it cross statistical significance?
    What's the implied iROAS on the spend change?*

Designed for physical-media use cases (TV, OOH, podcast, radio, DM)
where geo-based experiments are the only credible identification
strategy — but the same logic works for digital channels you can
selectively pause by region.

Method
------

**Geo matching.**  Treated DMAs are chosen by maximising similarity to
the remaining control pool.  Similarity is the Pearson correlation of
log-revenue between candidate DMAs, weighted by the revenue magnitude
match.  This is a lightweight alternative to full synthetic control —
fast, robust, and good enough for most practical experiments.

**Product families.**  When ads for one SKU are paused, some shoppers buy a
sibling SKU instead.  If the sibling is a control, that sale is counted twice:
treated revenue falls and control revenue rises.  Pass ``family_column`` to
assign and analyse whole families, so switching inside a family nets out.
Families are treated at random by default.  Switching between families is still
not corrected, so group products the way shoppers substitute them.

**Power calculation.**  Applies the post-experiment standard errors to
past windows of the baseline, so the power matches the test that will
actually be run.  Reports both:

- ``power_at_expected_lift`` — probability the test rejects the null
  given the expected effect.
- ``minimum_detectable_effect`` — smallest lift the test can reliably
  detect at 80 % power.

**Post-experiment analysis.**  The lift is the pre-to-post growth of the
treated geos relative to the control geos.  Its uncertainty is measured
two ways, and a result is significant only if both agree:

- *Across geos.*  Each geo is reduced to one growth number, and the spread
  of growth between geos sets the standard error.  Collapsing time this way
  keeps the test valid when a geo's revenue drifts for weeks at a time.
- *Across periods.*  The week-to-week variation of the treated/control ratio
  sets the standard error.  This catches noise shared by the treated geos.

Neither can detect a one-off shock that hits all treated geos, and no
controls, during the test.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

# Unit columns that hold products, where shoppers can switch between units.
_PRODUCT_COLUMNS = {"asin", "sku", "upc", "gtin", "item", "item_id", "product", "product_id"}


def _substitution_warning(geo_column: str) -> list[str]:
    if geo_column.lower() not in _PRODUCT_COLUMNS:
        return []
    return [
        "Shoppers may switch from treated products to similar control products, "
        "which overstates the ad effect. Pass family_column to test whole "
        "product families."
    ]


def _family_of(df: pd.DataFrame, geo_column: str, family_column: str) -> dict:
    """Map each unit to its one family."""
    if family_column not in df.columns:
        raise ValueError(f"family_column {family_column!r} is not in the data.")
    pairs = df[[geo_column, family_column]].drop_duplicates()
    unlabelled = pairs.loc[pairs[family_column].isna(), geo_column]
    if len(unlabelled):
        raise ValueError(f"Units without a family: {sorted(unlabelled)}")
    repeated = pairs.loc[pairs[geo_column].duplicated(), geo_column]
    if len(repeated):
        raise ValueError(f"Units in more than one family: {sorted(set(repeated))}")
    return dict(zip(pairs[geo_column], pairs[family_column]))


# ── Pre-experiment design ─────────────────────────────────────────────────────


@dataclass
class GeoHoldoutDesign:
    """Output of :func:`design_geo_holdout`."""

    treated_geos: list[str]
    control_geos: list[str]
    duration_weeks: int
    expected_lift_pct: float
    significance_level: float
    power_at_expected_lift: float
    minimum_detectable_effect: float    # smallest lift detectable at 80% power
    baseline_treated_weekly: float       # avg weekly revenue across treated geos
    baseline_control_weekly: float
    baseline_variance: float
    similarity_score: float              # 0-1, treated-vs-control fit quality
    rationale: str
    warnings: list[str] = field(default_factory=list)
    assignment: str = "similar"          # random | similar | manual
    seed: int | None = None              # reproduces a random assignment
    treated_families: list[str] | None = None
    control_families: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "treated_geos": self.treated_geos,
            "control_geos": self.control_geos,
            "duration_weeks": self.duration_weeks,
            "expected_lift_pct": round(self.expected_lift_pct, 4),
            "significance_level": self.significance_level,
            "power_at_expected_lift": round(self.power_at_expected_lift, 3),
            "minimum_detectable_effect": round(self.minimum_detectable_effect, 4),
            "baseline_treated_weekly": round(self.baseline_treated_weekly, 2),
            "baseline_control_weekly": round(self.baseline_control_weekly, 2),
            "baseline_variance": round(self.baseline_variance, 2),
            "similarity_score": round(self.similarity_score, 3),
            "rationale": self.rationale,
            "warnings": self.warnings,
            "assignment": self.assignment,
            "seed": self.seed,
            "treated_families": self.treated_families,
            "control_families": self.control_families,
        }

    def summary(self) -> str:
        lines = [
            "Geo Holdout Experiment Design",
            "=" * 50,
            f"Treated DMAs:        {', '.join(self.treated_geos)}",
            f"Control DMAs:        {len(self.control_geos)} geos "
            f"({', '.join(self.control_geos[:4])}"
            f"{'...' if len(self.control_geos) > 4 else ''})",
            f"Duration:            {self.duration_weeks} weeks",
            f"Assignment:          {self.assignment}"
            + (f" (seed {self.seed})" if self.seed is not None else ""),
            "",
            f"Expected lift:       {self.expected_lift_pct:.1%}",
            f"Power at expected:   {self.power_at_expected_lift:.0%}",
            f"Min detectable:      {self.minimum_detectable_effect:.1%} (at 80% power)",
            f"Significance level:  {self.significance_level:.0%}",
            "",
            f"Baseline (treated):  ${self.baseline_treated_weekly:,.0f}/wk avg",
            f"Baseline (control):  ${self.baseline_control_weekly:,.0f}/wk avg",
            f"Treated/control fit: {self.similarity_score:.2f} "
            f"({'good' if self.similarity_score > 0.7 else 'acceptable' if self.similarity_score > 0.5 else 'POOR — pick different geos'})",
            "",
            f"Rationale: {self.rationale}",
        ]
        if self.treated_families is not None:
            lines.insert(2, f"Treated families:    {', '.join(map(str, self.treated_families))}")
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.warnings:
                lines.append(f"  ! {w}")
        return "\n".join(lines)


def design_geo_holdout(
    baseline: pd.DataFrame,
    *,
    n_treated: int = 3,
    duration_weeks: int = 4,
    expected_lift_pct: float = 0.05,
    significance_level: float = 0.05,
    treated_geos: list[str] | None = None,
    family_column: str | None = None,
    assignment: str | None = None,
    seed: int | None = None,
    geo_column: str = "geo",
    date_column: str = "date",
    revenue_column: str = "revenue",
) -> GeoHoldoutDesign:
    """
    Design a geo holdout experiment from historical baseline revenue.

    The function picks treated geos, then runs a diff-in-diff power
    calculation against the proposed lift.

    Parameters
    ----------
    baseline : DataFrame
        Long-format historical data with columns ``geo``, ``date``,
        ``revenue``.  Recommended: 12-26 weeks of weekly observations
        across at least 5 geos.
    n_treated : int, default 3
        How many geos to treat (rest become controls).  With
        ``family_column``, how many families.
    duration_weeks : int, default 4
        Planned experiment duration.
    expected_lift_pct : float, default 0.05
        Lift you expect the spend change to produce (e.g. 5%).  Drives
        power calculation.
    significance_level : float, default 0.05
        Statistical significance threshold (alpha).
    treated_geos : list[str], optional
        If provided, use these as the treated set instead of
        auto-selecting.  Useful when the brand has constraints
        (e.g. "must include NYC, must exclude LA").
    family_column : str, optional
        Column naming each unit's product family.  Whole families are treated
        together, and power is calculated across families.
    assignment : {"random", "similar"}, optional
        ``"random"`` draws the treated set by lot.  ``"similar"`` picks the
        units that best track the rest, which is not randomised.  Defaults to
        ``"random"`` with ``family_column`` and ``"similar"`` without it.
    seed : int, optional
        Seed for random assignment.  If omitted, one is drawn and reported in
        the design so the assignment can be reproduced.
    geo_column, date_column, revenue_column : str
        Override column names if your DataFrame uses different ones.

    Returns
    -------
    GeoHoldoutDesign
        Power assumes the test period behaves like the baseline.  If geos trend
        apart steadily, real power is lower than reported.
    """
    warnings: list[str] = []
    df = baseline.copy()
    df[date_column] = pd.to_datetime(df[date_column])

    geos = sorted(df[geo_column].unique())
    if assignment not in (None, "random", "similar"):
        raise ValueError("assignment must be 'random' or 'similar'.")

    # Pivot to wide format, one column per unit of assignment (geo or family)
    if family_column is None:
        noun = "geos"
        family_of = {g: g for g in geos}
        warnings += _substitution_warning(geo_column)
    else:
        noun = "families"
        family_of = _family_of(df, geo_column, family_column)
    wide = df.assign(_unit=df[geo_column].map(family_of)).pivot_table(
        index=date_column, columns="_unit", values=revenue_column, aggfunc="sum"
    ).fillna(0)
    units = list(wide.columns)

    if len(units) < 4:
        warnings.append(
            f"Only {len(units)} {noun} in baseline data. Recommend ≥5 for a "
            "credible treated/control split."
        )
    if n_treated >= len(units):
        raise ValueError(
            f"n_treated ({n_treated}) must be less than total {noun} ({len(units)})."
        )

    if treated_geos is not None:
        missing = set(treated_geos) - set(geos)
        if missing:
            raise ValueError(f"Treated geos not found in baseline: {missing}")
        assignment, seed = "manual", None
        chosen = {family_of[g] for g in treated_geos}
        treated_units = [u for u in units if u in chosen]
        split = [g for g in geos if family_of[g] in chosen and g not in treated_geos]
        if split:
            warnings.append(
                "Only part of a family is treated. The family will be analysed as "
                f"treated, including its other units: {', '.join(map(str, split))}."
            )
        if len(treated_units) == len(units):
            raise ValueError(f"No control {noun}. At least one must stay untreated.")
    else:
        assignment = assignment or ("similar" if family_column is None else "random")
        if assignment == "random":
            if seed is None:
                seed = int(np.random.default_rng().integers(2**32))
            picks = np.random.default_rng(seed).choice(len(units), n_treated, replace=False)
            treated_units = [units[i] for i in sorted(picks)]
        else:
            seed = None
            treated_units, _ = _select_treated_geos(wide, n_treated)
        if family_column is None:
            treated_geos = treated_units
        else:
            treated_geos = [g for g in geos if family_of[g] in treated_units]
    similarity = _similarity_score(wide, treated_units)

    control_units = [u for u in units if u not in treated_units]
    control_geos = [g for g in geos if family_of[g] in control_units]

    # Baseline weekly revenue + variance
    weekly_treated = wide[treated_units].sum(axis=1)
    weekly_control = wide[control_units].sum(axis=1)
    baseline_treated = float(weekly_treated.mean())
    baseline_control = float(weekly_control.mean())
    # Pooled variance of the (treated - control)/control ratio, which is
    # roughly the noise floor of our diff-in-diff estimator
    ratio_series = (weekly_treated / baseline_treated) - (
        weekly_control / baseline_control
    )
    baseline_variance = float(ratio_series.var()) if len(ratio_series) > 1 else 0.0

    # Power calc: the standard errors analyze_geo_holdout would use, averaged
    # over past windows of the planned length.
    checks = _baseline_standard_errors(wide, treated_units, duration_weeks)
    if baseline_variance <= 0 or not checks:
        power = 0.0
        mde = float("inf")
        warnings.append(
            "Power could not be calculated. Check that the baseline has real "
            f"variation, at least 3 {noun}, and more periods than the planned test."
        )
    else:
        power, mde = 1.0, 0.0
        for se, dof in checks:
            t_alpha = stats.t.ppf(1 - significance_level / 2, dof)
            shift = abs(np.log1p(expected_lift_pct)) / se
            power = min(power, float(stats.nct.sf(t_alpha, dof, shift)))
            mde = max(mde, float(np.expm1(se * (t_alpha + stats.t.ppf(0.8, dof)))))

    if power < 0.5:
        warnings.append(
            f"Power at expected lift is only {power:.0%}. Consider running "
            f"the test longer ({int(duration_weeks * (0.8 / max(power, 0.1)))}+ weeks) "
            "or expecting a larger lift."
        )

    if similarity < 0.5:
        warnings.append(
            f"Treated/control similarity is {similarity:.2f} — below the 0.5 "
            "rough threshold. The diff-in-diff estimator assumes treated and "
            "control geos move together pre-treatment. Consider hand-picking "
            "more similar geos."
        )

    how = {
        "random": "at random",
        "similar": "to maximise pre-period correlation with the rest",
        "manual": "by hand",
    }[assignment]
    rationale = (
        f"Selected {len(treated_units)} treated {noun} {how}, leaving "
        f"{len(control_units)} control {noun}. At {duration_weeks} "
        f"weeks of duration, the experiment can detect a {mde:.1%} lift at 80% power "
        f"(alpha={significance_level:.0%})."
    )

    return GeoHoldoutDesign(
        treated_geos=treated_geos,
        control_geos=control_geos,
        duration_weeks=duration_weeks,
        expected_lift_pct=expected_lift_pct,
        significance_level=significance_level,
        power_at_expected_lift=power,
        minimum_detectable_effect=mde,
        baseline_treated_weekly=baseline_treated,
        baseline_control_weekly=baseline_control,
        baseline_variance=baseline_variance,
        similarity_score=similarity,
        rationale=rationale,
        warnings=warnings,
        assignment=assignment,
        seed=seed,
        treated_families=treated_units if family_column is not None else None,
        control_families=control_units if family_column is not None else None,
    )


def _select_treated_geos(wide: pd.DataFrame, n_treated: int) -> tuple[list[str], float]:
    """
    Greedy selection: pick the set of n_treated geos that maximises
    similarity to the remaining control pool.

    Similarity = mean Pearson correlation of log-revenue series.
    """
    geos = list(wide.columns)
    log_rev = np.log1p(wide)

    # Greedy: at each step add the candidate geo that yields the highest
    # treated-vs-control similarity. Always return n_treated geos (callers
    # explicitly asked for that many); the final similarity score reflects
    # the final selection, not the intermediate maximum.
    remaining = set(geos)
    selected: list[str] = []

    for _ in range(n_treated):
        best_candidate = None
        best_candidate_score = -np.inf
        for cand in remaining:
            trial = selected + [cand]
            score = _similarity_score(wide, trial, log_rev=log_rev)
            if score > best_candidate_score:
                best_candidate_score = score
                best_candidate = cand
        if best_candidate is None:
            break
        selected.append(best_candidate)
        remaining.discard(best_candidate)

    final_score = _similarity_score(wide, selected, log_rev=log_rev) if selected else 0.0
    return selected, float(final_score)


def _similarity_score(
    wide: pd.DataFrame, treated: list[str], log_rev: pd.DataFrame | None = None
) -> float:
    """Mean Pearson correlation of log-revenue between treated set and rest."""
    if log_rev is None:
        log_rev = np.log1p(wide)
    treated_mean = log_rev[treated].mean(axis=1)
    controls = [g for g in wide.columns if g not in treated]
    if not controls:
        return 0.0
    control_mean = log_rev[controls].mean(axis=1)
    if treated_mean.std() == 0 or control_mean.std() == 0:
        return 0.0
    return float(treated_mean.corr(control_mean))


# ── Post-experiment analysis ──────────────────────────────────────────────────


def _lift_standard_errors(
    pre: pd.DataFrame, post: pd.DataFrame, treated: list[str]
) -> list[tuple[float, int]]:
    """
    Standard error of log(1 + lift) measured across geos and across periods.

    ``pre`` and ``post`` are period x geo revenue.  Returns ``(standard error,
    degrees of freedom)`` pairs, or an empty list when there is too little data
    for either measurement.
    """
    is_treated = pre.columns.isin(treated)

    # Across geos: the lift is a ratio of revenue-weighted mean growth rates.
    baseline = pre.mean().to_numpy(dtype=float)
    after = post.mean().to_numpy(dtype=float)
    squares, denominator, scale, n_geos = 0.0, 0.0, 0.0, 0
    for group in (is_treated, ~is_treated):
        base, end = baseline[group & (baseline > 0)], after[group & (baseline > 0)]
        if len(base) == 0 or end.sum() <= 0:
            return []
        weights = base / base.sum()
        growth = end / base
        residuals = growth / (weights @ growth) - 1
        squares += float(residuals @ residuals)
        # Expected sum of squares around a weighted mean, per unit of variance.
        denominator += len(base) * (1 + weights @ weights) - 2
        scale += weights @ weights
        n_geos += len(base)

    # Across periods: variation of the treated/control ratio within each period.
    ratios = []
    for wide in (pre, post):
        control = wide.loc[:, ~is_treated].sum(axis=1).to_numpy(dtype=float)
        ratio = wide.loc[:, is_treated].sum(axis=1).to_numpy(dtype=float)[control > 0]
        ratio = ratio / control[control > 0]
        if len(ratio) < 2 or ratio.mean() <= 0:
            return []
        ratios.append(ratio / ratio.mean() - 1)
    n_pre, n_post = len(ratios[0]), len(ratios[1])

    if n_geos < 3:
        return []
    time_variance = sum(float(r @ r) for r in ratios) / (n_pre + n_post - 2)
    return [
        (float(np.sqrt(squares / denominator * scale)), n_geos - 2),
        (float(np.sqrt(time_variance * (1 / n_pre + 1 / n_post))), n_pre + n_post - 2),
    ]


def _baseline_standard_errors(
    wide: pd.DataFrame, treated: list[str], duration_weeks: int
) -> list[tuple[float, int]]:
    """Typical :func:`_lift_standard_errors` over past windows of the baseline."""
    if len(wide) < 2:
        return []
    days = float(np.median(np.diff(wide.index.values) / np.timedelta64(1, "D")))
    length = max(2, round(duration_weeks * 7 / days))
    windows = []
    for start in range(max(2, len(wide) // 2), len(wide) - length + 1):
        checks = _lift_standard_errors(
            wide.iloc[:start], wide.iloc[start : start + length], treated
        )
        if checks and all(se > 0 for se, _ in checks):
            windows.append(checks)
    if not windows:
        return []
    return [
        (float(np.sqrt(np.mean([w[i][0] ** 2 for w in windows]))), windows[-1][i][1])
        for i in range(2)
    ]


def _format_p(p_value: float) -> str:
    return "<0.001" if p_value < 0.001 else f"{p_value:.3f}"


@dataclass
class GeoHoldoutResult:
    """Output of :func:`analyze_geo_holdout`."""

    measured_lift_pct: float                  # observed lift in treated vs control
    confidence_interval: list[float]          # 95% CI on the lift
    is_significant: bool
    verdict: str                              # LIFT_DETECTED | NEGATIVE_LIFT | NO_EFFECT | INCONCLUSIVE
    p_value: float
    implied_iroas: float | None            # if spend_change is provided
    spend_change: float | None
    treated_geos: list[str]
    control_geos: list[str]
    pre_period_treated_baseline: float
    post_period_treated_actual: float
    counterfactual_estimate: float            # what treated would have been without treatment
    rationale: str
    warnings: list[str] = field(default_factory=list)
    # With family_column, lift and revenue figures are for whole families.
    treated_families: list[str] | None = None
    control_families: list[str] | None = None

    def to_dict(self) -> dict:
        return {
            "measured_lift_pct": round(self.measured_lift_pct, 4),
            "confidence_interval": [round(x, 4) for x in self.confidence_interval],
            "is_significant": self.is_significant,
            "verdict": self.verdict,
            "p_value": round(self.p_value, 4),
            "implied_iroas": (
                round(self.implied_iroas, 2) if self.implied_iroas is not None else None
            ),
            "spend_change": (
                round(self.spend_change, 2) if self.spend_change is not None else None
            ),
            "treated_geos": self.treated_geos,
            "control_geos": self.control_geos,
            "pre_period_treated_baseline": round(self.pre_period_treated_baseline, 2),
            "post_period_treated_actual": round(self.post_period_treated_actual, 2),
            "counterfactual_estimate": round(self.counterfactual_estimate, 2),
            "rationale": self.rationale,
            "warnings": self.warnings,
            "treated_families": self.treated_families,
            "control_families": self.control_families,
        }

    def summary(self) -> str:
        ci_lo, ci_hi = self.confidence_interval
        lines = [
            "Geo Holdout Experiment — Results",
            "=" * 50,
            f"Verdict:             {self.verdict}",
            f"Measured lift:       {self.measured_lift_pct:+.1%}",
            f"95% CI:              [{ci_lo:+.1%}, {ci_hi:+.1%}]",
            f"p-value:             {_format_p(self.p_value)}",
            "",
            f"Treated DMAs:        {', '.join(self.treated_geos)}",
            f"Control DMAs:        {len(self.control_geos)} geos",
            "",
            f"Pre-period baseline: ${self.pre_period_treated_baseline:,.0f}/wk (treated)",
            f"Post-period actual:  ${self.post_period_treated_actual:,.0f}/wk (treated)",
            f"Counterfactual est:  ${self.counterfactual_estimate:,.0f}/wk "
            f"(what treated would have been)",
        ]
        if self.implied_iroas is not None:
            lines.append("")
            lines.append(f"Spend change:        ${self.spend_change:,.0f}")
            lines.append(f"Implied iROAS:       {self.implied_iroas:.2f}x")
        lines.append("")
        lines.append(f"Rationale: {self.rationale}")
        if self.treated_families is not None:
            lines.insert(7, f"Treated families:    {', '.join(map(str, self.treated_families))}")
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.warnings:
                lines.append(f"  ! {w}")
        return "\n".join(lines)


def analyze_geo_holdout(
    revenue: pd.DataFrame,
    *,
    treated_geos: list[str],
    pre_period_end: str,
    post_period_start: str,
    spend_change: float | None = None,
    family_column: str | None = None,
    geo_column: str = "geo",
    date_column: str = "date",
    revenue_column: str = "revenue",
    significance_level: float = 0.05,
    no_effect_margin: float = 0.01,
) -> GeoHoldoutResult:
    """
    Analyse a completed geo holdout experiment.

    Computes the diff-in-diff between treated and control DMAs across the
    pre and post periods.  The p-value and CI are the more cautious of two
    t-tests, one across geos and one across periods (see the module docstring).
    Needs at least 3 geos and 2 periods on each side; with less, the lift is
    still estimated but the verdict is INCONCLUSIVE.

    Parameters
    ----------
    revenue : DataFrame
        Long-format ``geo, date, revenue`` covering BOTH pre-period and
        post-period.
    treated_geos : list[str]
        DMAs that received the treatment (paused spend, scaled spend, etc.).
    pre_period_end : str
        Date string (inclusive) marking the end of the baseline period.
    post_period_start : str
        Date string (inclusive) marking the start of the experiment period.
    spend_change : float, optional
        Net spend change in treated geos during the post period.  When
        provided, the result includes ``implied_iroas``.
    family_column : str, optional
        Column naming each unit's product family.  Revenue is summed by family
        before the comparison, so sales that switch between siblings net out.
        A family counts as treated if any of its units was treated, which also
        makes this safe for a test that paused only part of a family.
    significance_level : float, default 0.05
        alpha for the verdict.
    no_effect_margin : float, default 0.01
        NO_EFFECT is reported only when the whole CI lies within this distance
        of zero.  A wide CI around a small estimate is INCONCLUSIVE.

    Returns
    -------
    GeoHoldoutResult
    """
    df = revenue.copy()
    df[date_column] = pd.to_datetime(df[date_column])
    pre_end = pd.to_datetime(pre_period_end)
    post_start = pd.to_datetime(post_period_start)

    if post_start <= pre_end:
        raise ValueError("post_period_start must be after pre_period_end.")

    all_geos = sorted(df[geo_column].unique())
    missing = set(treated_geos) - set(all_geos)
    if missing:
        raise ValueError(f"Treated geos not present in revenue data: {missing}")
    noun = "geos" if family_column is None else "families"
    if family_column is None:
        family_of = {g: g for g in all_geos}
        warnings = _substitution_warning(geo_column)
    else:
        family_of = _family_of(df, geo_column, family_column)
        warnings = []
    df["_unit"] = df[geo_column].map(family_of)
    treated_units = {family_of[g] for g in treated_geos}
    control_geos = [g for g in all_geos if family_of[g] not in treated_units]
    if not control_geos:
        raise ValueError(f"No control {noun}. At least one must be untreated.")

    # A geo with no baseline revenue (e.g. a SKU launched mid-test) has no growth
    # rate, and counting its revenue would look like growth in its group.
    baseline = df[df[date_column] <= pre_end].groupby(geo_column)[revenue_column].sum()
    excluded = [g for g in all_geos if baseline.get(g, 0) <= 0]
    df = df[~df[geo_column].isin(excluded)]
    treated_geos = [g for g in treated_geos if g not in excluded]
    control_geos = [g for g in control_geos if g not in excluded]

    pre_mask = df[date_column] <= pre_end
    post_mask = df[date_column] >= post_start
    treated_mask = df["_unit"].isin(treated_units)

    pre_treated = df.loc[pre_mask & treated_mask, revenue_column].sum()
    pre_control = df.loc[pre_mask & ~treated_mask, revenue_column].sum()
    post_treated = df.loc[post_mask & treated_mask, revenue_column].sum()
    post_control = df.loc[post_mask & ~treated_mask, revenue_column].sum()

    # Diff-in-diff ratio: how much did treated change vs control?
    treated_ratio = post_treated / pre_treated if pre_treated > 0 else np.nan
    control_ratio = post_control / pre_control if pre_control > 0 else np.nan
    lift = treated_ratio / control_ratio - 1 if control_ratio else np.nan

    # Counterfactual: what would treated have looked like if it grew like control?
    counterfactual = pre_treated * control_ratio if not np.isnan(control_ratio) else np.nan

    # Period x geo (or family) revenue for the standard errors
    pivot = df.pivot_table(
        index=date_column,
        columns="_unit",
        values=revenue_column,
        aggfunc="sum",
    ).fillna(0)
    pre_pivot = pivot.loc[pivot.index <= pre_end]
    post_pivot = pivot.loc[pivot.index >= post_start]

    n_post = len(post_pivot)
    checks = _lift_standard_errors(pre_pivot, post_pivot, list(treated_units))
    if checks:
        # A result must pass both checks: largest p-value, widest interval.
        log_lift = float(np.log1p(lift))
        p_value = max(
            float(2 * stats.t.sf(abs(log_lift) / se, dof)) if se > 0 else float(log_lift == 0)
            for se, dof in checks
        )
        half_width = max(se * float(stats.t.ppf(0.975, dof)) for se, dof in checks)
        lo = float(np.expm1(log_lift - half_width))
        hi = float(np.expm1(log_lift + half_width))
    else:
        lo, hi = float("nan"), float("nan")
        p_value = float("nan")

    is_significant = (not np.isnan(p_value)) and p_value < significance_level
    if is_significant and lift > 0:
        verdict = "LIFT_DETECTED"
    elif is_significant and lift < 0:
        verdict = "NEGATIVE_LIFT"
    elif -no_effect_margin <= lo and hi <= no_effect_margin:
        verdict = "NO_EFFECT"
    else:
        verdict = "INCONCLUSIVE"

    implied_iroas = None
    if spend_change is not None and abs(spend_change) > 0:
        # Use the counterfactual gap as the incremental revenue
        incremental_rev = post_treated - counterfactual if not np.isnan(counterfactual) else np.nan
        if not np.isnan(incremental_rev):
            implied_iroas = float(incremental_rev / spend_change)

    if checks:
        evidence = (
            f"{'statistically significant' if is_significant else 'not statistically significant'} "
            f"at alpha={significance_level:.0%} "
            f"(p={_format_p(p_value)}, 95% CI [{lo:+.1%}, {hi:+.1%}])."
        )
    else:
        evidence = (
            f"not testable: at least 3 {noun} and 2 periods before and after the "
            "start, all with revenue, are needed to measure uncertainty."
        )
    treated_names = sorted(set(df.loc[treated_mask, "_unit"]))
    control_names = sorted(set(df.loc[~treated_mask, "_unit"]))
    label = "DMAs" if family_column is None else "families"
    rationale = (
        f"Compared post-period revenue ratio in {len(treated_names)} treated {label} "
        f"({treated_ratio:.2f}) to {len(control_names)} control {label} ({control_ratio:.2f}). "
        f"The {lift:+.1%} relative lift is {evidence}"
    )
    untreated_siblings = [
        g for g in all_geos
        if family_of[g] in treated_units and g not in treated_geos and g not in excluded
    ]
    if untreated_siblings:
        rationale += (
            " Lift is for whole treated families, including units that were not treated "
            f"themselves: {', '.join(map(str, untreated_siblings))}."
        )
    if excluded:
        rationale += f" Excluded, no baseline revenue: {', '.join(map(str, excluded))}."

    return GeoHoldoutResult(
        measured_lift_pct=float(lift) if not np.isnan(lift) else 0.0,
        confidence_interval=[lo, hi],
        is_significant=bool(is_significant),
        verdict=verdict,
        p_value=float(p_value) if not np.isnan(p_value) else 1.0,
        implied_iroas=implied_iroas,
        spend_change=spend_change,
        treated_geos=list(treated_geos),
        control_geos=control_geos,
        pre_period_treated_baseline=float(pre_treated / max(len(pre_pivot), 1)),
        post_period_treated_actual=float(post_treated / max(n_post, 1)),
        counterfactual_estimate=(
            float(counterfactual / max(n_post, 1)) if not np.isnan(counterfactual) else 0.0
        ),
        rationale=rationale,
        warnings=warnings,
        treated_families=treated_names if family_column is not None else None,
        control_families=control_names if family_column is not None else None,
    )
