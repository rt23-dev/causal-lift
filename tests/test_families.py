"""Holdouts on product families, where shoppers switch between sibling SKUs."""

import numpy as np
import pandas as pd
import pytest

from causal_lift import analyze_geo_holdout, design_geo_holdout

N_FAMILIES, PRE, POST = 10, 20, 4
DATES = pd.date_range("2025-01-06", periods=PRE + POST, freq="W-MON")
SKUS = [f"F{f}-S{i}" for f in range(N_FAMILIES) for i in range(3)]
FAMILY = np.repeat(np.arange(N_FAMILIES), 3)


def _wide(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 0.02, (len(DATES), 1)) + rng.normal(0, 0.03, (len(DATES), len(SKUS)))
    return rng.uniform(20_000, 80_000, len(SKUS)) * np.exp(noise)


def _frame(wide: np.ndarray) -> pd.DataFrame:
    return pd.DataFrame({
        "date": np.repeat(DATES, len(SKUS)),
        "sku": np.tile(SKUS, len(DATES)),
        "family": np.tile([f"F{f}" for f in FAMILY], len(DATES)),
        "revenue": wide.ravel(),
    })


def _baseline(seed: int = 0) -> pd.DataFrame:
    return _frame(_wide(seed)).query("date < @DATES[@PRE]")


def _pause(wide: np.ndarray, paused: list[str], effect: float, switch: float):
    """Paused SKUs lose `effect`; siblings pick up the share `switch` of it."""
    after = wide.copy()
    lost_total = 0.0
    for sku in paused:
        i = SKUS.index(sku)
        lost = wide[PRE:, i] * effect
        siblings = [j for j in range(len(SKUS)) if FAMILY[j] == FAMILY[i] and j != i]
        after[PRE:, i] -= lost
        for j in siblings:
            after[PRE:, j] += lost * switch / len(siblings)
        lost_total += lost.sum()
    return _frame(after), lost_total


def _analyze(data: pd.DataFrame, paused: list[str], **kwargs):
    return analyze_geo_holdout(
        data, treated_geos=paused, pre_period_end=DATES[PRE - 1],
        post_period_start=DATES[PRE], geo_column="sku", **kwargs,
    )


# ── Design ────────────────────────────────────────────────────────────────────


def test_whole_families_are_treated():
    design = design_geo_holdout(
        _baseline(), n_treated=3, geo_column="sku", family_column="family", seed=1
    )
    assert len(design.treated_families) == 3
    assert len(design.treated_geos) == 9
    assert {g.split("-")[0] for g in design.treated_geos} == set(design.treated_families)
    assert not {g.split("-")[0] for g in design.control_geos} & set(design.treated_families)
    assert len(design.control_geos) == 21
    assert "Treated families" in design.summary()


def test_unseeded_design_reports_a_seed_that_reproduces_it():
    options = {"n_treated": 3, "geo_column": "sku", "family_column": "family"}
    first = design_geo_holdout(_baseline(), **options)
    again = design_geo_holdout(_baseline(), seed=first.seed, **options)
    assert first.assignment == "random"
    assert first.treated_geos == again.treated_geos


def test_every_family_is_equally_likely_to_be_treated():
    # Short baseline: the draw does not depend on revenue, only on the names.
    data = _baseline().query("date < @DATES[4]")
    counts = pd.Series(0, index=[f"F{f}" for f in range(N_FAMILIES)])
    for seed in range(200):
        design = design_geo_holdout(
            data, n_treated=3, geo_column="sku", family_column="family", seed=seed
        )
        counts[design.treated_families] += 1
    # Expected 60 each, standard deviation 6.5; allow 4 standard deviations.
    assert counts.between(34, 86).all()


def test_geo_designs_keep_similarity_matching_unless_asked():
    data = _baseline()
    default = design_geo_holdout(data, geo_column="sku")
    assert default.assignment == "similar" and default.seed is None
    drawn = [
        tuple(design_geo_holdout(data, geo_column="sku", assignment="random", seed=s).treated_geos)
        for s in range(5)
    ]
    assert len(set(drawn)) > 1


def test_hand_picking_part_of_a_family_warns():
    design = design_geo_holdout(
        _baseline(), geo_column="sku", family_column="family", treated_geos=["F0-S0", "F1-S0"]
    )
    assert design.assignment == "manual"
    assert design.treated_geos == ["F0-S0", "F1-S0"]
    assert design.treated_families == ["F0", "F1"]
    assert "F0-S1" not in design.control_geos
    assert any("Only part of a family" in w for w in design.warnings)


def test_product_columns_without_families_warn():
    data = _baseline()
    assert any("switch" in w for w in design_geo_holdout(data, geo_column="sku").warnings)
    result = _analyze(_frame(_wide()), ["F0-S0", "F1-S0", "F2-S0"])
    assert "family_column" in result.summary()
    regions = data.rename(columns={"sku": "region"})
    assert not any("switch" in w for w in design_geo_holdout(regions, geo_column="region").warnings)


def test_bad_family_labels_are_rejected():
    data = _baseline()
    options = {"n_treated": 3, "geo_column": "sku"}
    with pytest.raises(ValueError, match="not in the data"):
        design_geo_holdout(data, family_column="nope", **options)
    with pytest.raises(ValueError, match="without a family"):
        design_geo_holdout(
            data.assign(family=data["family"].where(data["sku"] != "F0-S0")),
            family_column="family", **options,
        )
    moved = data["family"].where((data["sku"] != "F0-S0") | (data["date"] > DATES[3]), "F9")
    with pytest.raises(ValueError, match="more than one family"):
        design_geo_holdout(data.assign(family=moved), family_column="family", **options)
    with pytest.raises(ValueError, match="total families"):
        design_geo_holdout(
            data, n_treated=10, geo_column="sku", family_column="family"
        )
    with pytest.raises(ValueError, match="assignment"):
        design_geo_holdout(data, assignment="matched", **options)


# ── Analysis ──────────────────────────────────────────────────────────────────


def _simulate(by_family: bool, whole_families: bool, n: int = 60):
    """Mean reported iROAS and CI coverage. The paused SKUs' own iROAS is 1.0."""
    iroas, covered = [], []
    for seed in range(n):
        rng = np.random.default_rng(1_000 + seed)
        families = rng.choice(N_FAMILIES, 4, replace=False)
        paused = [s for s, f in zip(SKUS, FAMILY)
                  if f in families and (whole_families or s.endswith("S0"))]
        wide = _wide(seed)
        data, lost = _pause(wide, paused, effect=0.3, switch=0.5)
        result = _analyze(
            data, paused, spend_change=-lost, family_column="family" if by_family else None
        )
        treated = np.isin(FAMILY, families) if by_family else np.isin(SKUS, paused)
        true_lift = -0.5 * lost / wide[PRE:, treated].sum()
        lo, hi = result.confidence_interval
        iroas.append(result.implied_iroas)
        covered.append(lo <= true_lift <= hi)
    return np.mean(iroas), np.mean(covered)


def test_family_test_recovers_net_return_when_half_the_sales_switch():
    iroas, coverage = _simulate(by_family=True, whole_families=True)
    assert iroas == pytest.approx(0.5, abs=0.05)
    assert coverage >= 0.85


def test_partly_paused_families_still_recover_net_return():
    iroas, coverage = _simulate(by_family=True, whole_families=False)
    assert iroas == pytest.approx(0.5, abs=0.08)
    assert coverage >= 0.85


def test_sku_level_analysis_overstates_return_when_sales_switch():
    """The bias family_column exists to remove; if this fails, the simulation is broken."""
    iroas, coverage = _simulate(by_family=False, whole_families=False)
    assert iroas > 0.9
    assert coverage < 0.5


def test_partly_paused_family_is_explained():
    result = _analyze(_frame(_wide()), ["F0-S0", "F1-S0", "F2-S0"], family_column="family")
    assert result.treated_families == ["F0", "F1", "F2"]
    assert len(result.control_families) == 7
    assert "F0-S1" not in result.control_geos
    assert "F0-S1" in result.rationale
    assert result.to_dict()["treated_families"] == ["F0", "F1", "F2"]


def test_no_untreated_family_is_an_error():
    with pytest.raises(ValueError, match="No control families"):
        _analyze(_frame(_wide()), SKUS[::3], family_column="family")
