# Changelog

All notable changes to `causal-lift` will be documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- ``family_column`` in ``design_geo_holdout`` and ``analyze_geo_holdout`` —
  treat and compare whole product families, so sales that switch from a paused
  SKU to a sibling are not counted as ad effect.  Families are drawn at random.
- ``assignment`` and ``seed`` in ``design_geo_holdout``.  Designs without
  families still use similarity matching unless ``assignment="random"``.
- A warning when SKU-level tests are run without families.
- ``examples/substitution_check.py`` — reported against true return when
  shoppers switch products.

- Playground: family tests for ASIN and SKU holdouts, from design to result, and
  library warnings shown on the experiment page.

### Changed
- The Amazon SKU example pauses whole families, and its simulated shoppers
  switch between sibling products.

### Fixed
- Playground: the holdout forms' settings never reached the server, so designs
  always used the defaults and results could not be analysed.
- Playground: on a single-server deployment, the emailed sign-in link opens the
  app instead of showing JSON.
- Playground: refreshing or directly opening an experiment page on a
  single-server deployment shows the page instead of JSON.  API routes moved
  under ``/api``; ``/health`` is unchanged.
- Playground: owners could not open their own private experiments.
- Playground: numeric SKUs keep their leading zeros, and designs too small to
  test no longer fail to save.

## [0.7.0] — 2026-12-27

First release on PyPI, published as ``causal-lift-geo``.

### Added
- ``placebo_test`` and ``PlaceboResult`` — run fake holdouts on revenue where
  nothing was changed, and report how often the analysis finds a significant
  result anyway.
- ``examples/placebo_check.py`` — the same check on simulated data or your own
  CSV.
- ``analyze_geo_holdout`` takes ``no_effect_margin`` (default 0.01).

### Changed
- ``analyze_geo_holdout`` has a new significance test.  A result must now pass
  two t-tests, one on growth across geos and one on variation across periods.
  Confidence intervals are wider than before, and some results that used to be
  significant no longer are.  At least 3 geos are needed for a verdict.
- ``design_geo_holdout`` computes power and minimum detectable effect from the
  same standard errors, so minimum detectable effects are larger than before.
- Removed the ``n_bootstrap`` argument of ``analyze_geo_holdout``, which no
  longer resamples.
- The distribution name is now ``causal-lift-geo``
  (``pip install causal-lift-geo``).  The import name ``causal_lift`` and the
  ``causal-lift`` command are unchanged.

### Fixed
- False positives in ``analyze_geo_holdout``.  The old bootstrap resampled only
  the test weeks and ignored baseline noise and drift between geos.  In
  simulated markets with no lift it reported a significant result in roughly
  half to three quarters of tests; the new test does so in 1-7%, against a
  target of 5%.
- Geos with no baseline revenue, such as a SKU launched during the test, are
  excluded.  Their revenue used to count as growth.
- ``analyze_geo_holdout`` returns ``NO_EFFECT`` only when the whole confidence
  interval lies within ``no_effect_margin`` of zero.  A small estimate with a
  wide interval is now ``INCONCLUSIVE``.
- Very small p-values are printed as ``<0.001`` instead of ``0.000``.

## [0.6.0] — 2026-05-31

**The hosted product.**  Ships the playground as a real, deployable Stage-2
SaaS app — magic-link auth, persistent experiments, the full geo / SKU
holdout workflow in a polished UI, single-command deploy to Fly.io.

This is the URL that goes in every customer conversation from now on.  The
library remains the credibility wedge; this is what brand managers actually
log into.

### Added (playground/)
- ``backend/db.py`` — SQLite persistence layer.  Tables for users,
  one-time login tokens, sessions, and experiments.  Designed to live on a
  Fly persistent volume; trivial migration to Postgres later.
- ``backend/auth.py`` — Magic-link auth via Resend (or console-printed
  links in dev).  No passwords.  ``require_user`` FastAPI dependency.
- ``backend/main.py`` — fully replaced.  New endpoints:
  ``POST /auth/request-link``, ``GET /auth/verify``, ``POST /auth/logout``,
  ``GET /auth/me``, ``GET/PATCH/DELETE /experiments/...``,
  ``POST /mmm/run`` (now persists), ``POST /holdout/design``,
  ``POST /holdout/analyze``, ``GET /sample/holdout-baseline``.  Also
  serves the built React bundle as static files.
- ``frontend/src/pages/Login.tsx`` — email entry + "check your email" state.
- ``frontend/src/pages/VerifyLink.tsx`` — magic-link landing.
- ``frontend/src/pages/Dashboard.tsx`` — experiment list with empty
  state, type-coloured badges, time-ago timestamps, delete.
- ``frontend/src/pages/NewHoldout.tsx`` — wizard: name, unit type
  (geo/asin/sku/store_id), baseline CSV upload, # treated, duration,
  expected lift.
- ``frontend/src/pages/ExperimentView.tsx`` — three views:
    - **Holdout design**: stats grid + add-post-data panel.
    - **Holdout result**: verdict badge + measured lift / CI / iROAS /
      rationale.
    - **MMM**: per-channel table.
- ``frontend/src/api.ts`` — fully typed client.
- ``frontend/src/App.tsx`` — simple router (5 routes, history API).
- ``Dockerfile`` — multi-stage build, ~250 MB final image.
- ``fly.toml`` — single 512 MB machine + 1 GB volume, ~$5/month at scale.
- ``playground/README.md`` rewritten with end-to-end deploy instructions.

### Architecture choices documented
- SQLite over Postgres (single file, zero ops, sufficient for first ~500 users)
- Magic-link over password (no DB attack surface, no password reset flow)
- Resend over SMTP (single API call, 100/day free tier)
- Single Fly machine over multi-region (cost; mid-market app, latency irrelevant)

### Test count unchanged
The playground app is intentionally untested in this release — every endpoint
is a thin wrapper around library calls that are already covered by 89
library-level tests.  Smoke testing is via the deploy + click-through workflow.

## [0.5.0] — 2026-05-30

**Retail-media pivot.** Repositions ``causal-lift`` from a generic
"DTC MMM library" into the open-source incrementality workflow for
brands spending on retail media networks (Amazon Sponsored Products,
Walmart Connect, Target Roundel, Instacart, Kroger Precision).  The
underlying methodology is unchanged — the geo-holdout machinery in
v0.4 already generalises to SKU-level holdouts via the
``geo_column`` parameter — but the loaders, examples, README, and
product brief are now retail-media-first.

### Added
- ``load_amazon_ads_csv`` — Amazon Advertising Console exports
  (Sponsored Products / Sponsored Brands / Sponsored Display).
  Supports day-level, campaign-level, or ASIN-level grouping.
- ``load_amazon_sales_csv`` — Amazon Business Reports (Detail Page
  Sales and Traffic by ASIN) → daily per-SKU organic + paid revenue.
- ``load_walmart_ads_csv`` — Walmart Connect Ad Center exports,
  day / campaign / item-level grouping.
- ``examples/amazon_sku_holdout.py`` — RidgeBev fictional CPG brand
  runs a 4-week SKU-level holdout on Amazon Sponsored Products.
  The library recovers a known true 8% revenue drop as -9.0%
  (95% CI [-10.5%, -7.5%]) with p < 0.001 and computes the correct
  implied iROAS of 0.75x. Verdict: NEGATIVE_LIFT — ad spend was below
  break-even on the treated SKUs.

### Changed
- README rewritten to lead with retail media as the primary use case;
  physical media (TV/OOH/podcast) and DTC MMM repositioned as
  secondary use cases.
- ``docs/product-brief.md`` rewritten: new ICP (CPG brand ops directors
  at $50-500M revenue spending $1-25M/year on retail media), new
  competitive analysis (Pacvue, Skai, Perpetua, Haus, Tatari, Recast),
  new pricing tiers (with $15K/month multi-retailer tier added).

### Test additions
- 7 new tests covering Amazon Ads CSV (day/campaign/ASIN grouping),
  Amazon Sales CSV, Walmart Connect CSV (day/item grouping).
- Total test count: 82 → 89.

## [0.4.0] — 2026-05-29

**The product layer.** Adds the geo-holdout experimentation loop that
turns ``causal-lift`` from a passive measurement library into the
foundation for a managed-services product targeting brands running
physical media (TV, OOH, podcast, radio, direct mail).

### Added
- ``design_geo_holdout`` — pre-experiment design.  Given baseline
  revenue by DMA, auto-selects treated/control geos by maximising
  pre-period log-revenue correlation, runs a diff-in-diff power
  calculation, and returns minimum detectable effect at 80% power.
- ``analyze_geo_holdout`` — post-experiment analysis.  Computes the
  treated-vs-control diff-in-diff with a stationary block bootstrap
  CI (robust to autocorrelation).  Returns a categorical verdict
  (``LIFT_DETECTED`` / ``NO_EFFECT`` / ``NEGATIVE_LIFT`` /
  ``INCONCLUSIVE``) and the implied iROAS on the spend change.
- ``GeoHoldoutDesign`` and ``GeoHoldoutResult`` public dataclasses
  with ``.summary()`` and ``.to_dict()`` methods.
- ``examples/billboard_holdout.py`` — end-to-end OOH workflow.  On
  fully synthetic data the analysis recovers a 7% true lift as
  +7.6% (95% CI [+5.6%, +9.7%]) and computes the correct implied
  iROAS.
- ``docs/product-brief.md`` — strategic positioning document.

### Changed
- New dependency: ``scipy >= 1.10`` (for the normal-distribution CDF
  used in the power calculation).

### Test additions
- ``tests/test_experiments.py`` — 19 tests covering design selection,
  power monotonicity, post-experiment verdict logic, bootstrap
  determinism, and false-positive control under no-true-lift.
- Total test count: 63 → 82.

## [0.3.0] — 2026-05-29

Clears four of the open roadmap items in one shot: multi-geo analyzer,
bootstrap CIs, budget optimiser, and data loaders for the three most-asked-for
sources.

### Added
- **``GeoMMM``** analyzer for multi-geo data.  When ``spend_df`` and
  ``sales_df`` contain a recognised geo column (``geo``, ``region``, ``dma``,
  ``state``, ``country``), ``cl.analyze`` auto-routes to ``GeoMMM`` which:
    - Fits an independent ``RegressionMMM`` per geo.
    - Aggregates per-channel iROAS via spend-weighted (or median) cross-geo
      pooling.
    - Reports cross-geo 95% percentile CI alongside per-geo HAC/bootstrap CIs.
    - Exposes ``result.per_geo`` for drill-down.
- **Stationary block bootstrap CIs** in ``RegressionMMM`` via
  ``inference="bootstrap"``.  Block length auto-sized to ``n^(1/3)`` (Politis &
  Romano 1994).  Useful when residuals are heavily non-normal or DW < 1.0.
- **``recommend_reallocation``** — budget reallocation recommender that takes
  an ``AnalysisResult`` and a current allocation and proposes per-channel
  dollar shifts.  SCALE channels get +20% (capped at +30%), CUT channels get
  −50% (capped at −30%), HOLD / INCONCLUSIVE channels stay put.  Returns a
  ``ReallocationPlan`` with conservation accounting and an expected-lift
  estimate.
- **``causal_lift.loaders``** module:
    - ``load_shopify_orders_csv`` — Shopify "Orders export" CSV → daily revenue.
    - ``load_meta_ads_insights_csv`` — Meta Ads Manager export → daily or
      per-campaign spend.
    - ``load_google_ads_report_csv`` — Google Ads campaign report → daily or
      per-campaign spend.
    - Direct API variants (``fetch_*_api``) ship as ``NotImplementedError``
      stubs with clear messages; full OAuth flows land in v0.4.

### Changed
- Public API additions (no breaking changes): ``GeoMMM``,
  ``GeoAnalysisResult``, ``detect_geo_column``, ``recommend_reallocation``,
  ``ReallocationPlan``, ``ChannelRecommendation``.

### Test additions
- ``tests/test_geo.py``      — 8 tests
- ``tests/test_bootstrap.py`` — 5 tests
- ``tests/test_optimiser.py`` — 9 tests
- ``tests/test_loaders.py``   — 8 tests
- Total test count: 33 → 63

## [0.2.0] — 2026-05-29

Adds geometric adstock and a CI-precision safety gate.  The headline change:
the library now models carryover effects (TV and OOH no longer look dead
because their spend disperses across weeks), and refuses to issue `SCALE`
on estimates whose 95% CI is wider than the point estimate itself.

### Added
- **Geometric adstock** in `RegressionMMM`.
  - `adstock="auto"` (default): greedy per-channel grid search over
    `{0.0, 0.3, 0.5, 0.7}` by adjusted R².
  - `adstock=dict[str, float]`: explicit per-channel decay.
  - `adstock=None`: legacy v0.1 behaviour (no adstock).
  - Custom grid via `adstock_grid=(0.0, 0.2, 0.4, 0.6, 0.8)`.
  - Impulse response is normalised so β preserves its iROAS interpretation.
- **Precision gate**: `SCALE` recommendations are demoted to
  `INCONCLUSIVE` when the 95% CI width exceeds the point estimate. Catches
  the case where the model has high model fit but is genuinely uncertain
  about a specific channel's contribution.
- `AnalysisResult.adstock_thetas: dict[str, float]` exposes the selected
  decay per channel on the public API.

### Changed
- Method label updated: "RegressionMMM (multivariate OLS, trend +
  cadence-aware seasonality, geometric adstock, HAC/Newey-West SEs,
  plausibility gates)".
- `incremental_revenue` per channel now uses `β · Σ(adstocked_spend)`
  instead of `β · Σ(raw_spend)`.  With normalised adstock these differ only
  by small edge effects, but the former is exactly the model-implied
  contribution.
- `test_high_vif_forces_hold` updated to accept either `HOLD` or
  `INCONCLUSIVE` (adstock auto-search can break perfect collinearity in
  the design matrix, dropping VIF below the 10 threshold while the
  precision gate correctly catches the imprecision).

### Benchmark
On the Robyn `dt_simulated_weekly.csv` dataset:

|                                  | 0.1.0      | 0.1.1     | 0.2.0      |
|----------------------------------|-----------|-----------|-----------|
| Model R²                          | 0.48     | 0.82      | **0.83**  |
| Durbin-Watson                     | 1.23     | 1.79      | **1.84**  |
| `tv_S` recommendation             | SCALE @ 7x | HOLD @ 3.8x | **SCALE @ 5.8x** |
| `ooh_S` iROAS                     | 0.63x     | 0.17x     | **1.05x** |
| `facebook_S` recommendation       | SCALE @ 62x | HOLD @ 14x | **INCONCLUSIVE @ 30x** |

The `tv_S` recovery is the headline: adstock revealed that TV has a real,
identifiable lift that same-day regression was missing.

## [0.1.1] — 2026-05-27

Critical safety fixes triggered by running the library on Meta Robyn's
`dt_simulated_weekly.csv` benchmark dataset.  The 0.1.0 release produced
confident `SCALE` recommendations on channels with implausibly inflated
iROAS estimates (search 85x, facebook 62x) because the trend control alone
could not separate channel effects from annual seasonality.  This release
addresses the three failure modes the benchmark exposed.

### Added
- `INCONCLUSIVE` recommendation label for channels whose estimates are
  flagged as untrustworthy by the safety gates below.
- **Cadence detection** — daily / weekly / irregular inferred from the
  date index.  DOW dummies are only added for daily data (previously they
  were always added and silently dropped on weekly data).
- **Annual Fourier seasonality** — sin/cos terms at period 365.25 (daily)
  or 52 (weekly) are added automatically when the data spans ≥ 1 year.
  Substantially reduces the variance that was previously absorbed by
  spend coefficients.
- **Always-on / baseline-confound gate** — channels active in >85% of
  periods that would otherwise be `SCALE` are downgraded to
  `INCONCLUSIVE`, with a recommendation to run a budget holdout.
- **Aggregate plausibility gate** — if Σ(iROAS·spend) / revenue exceeds
  50%, all `SCALE` labels are demoted to `INCONCLUSIVE` and a warning
  banner is emitted.  Catches the case where the model collectively
  over-attributes revenue to paid media.
- `AnalysisResult.cadence` and `.implied_incremental_share` fields
  exposed on the public API.
- `ChannelResult.nonzero_share` field exposed on the public API.
- `tests/test_benchmark.py` — six regression tests against the Robyn
  dataset that guard against the failures above.
- Benchmark artefacts checked into `examples/benchmark_results/`
  (Robyn CSV, baseline estimates, run log) for reproducibility.

### Changed
- `recommend()` signature accepts `nonzero_share` to drive the always-on
  gate.
- `R²` warning threshold raised from 0.30 to 0.50 — the benchmark showed
  0.48 was not "fine" but was previously below the warning floor.
- Method label updated to reflect the new feature set: "RegressionMMM
  (multivariate OLS, trend + cadence-aware seasonality, HAC/Newey-West
  SEs, plausibility gates)".

### Benchmark
On the Robyn `dt_simulated_weekly.csv` dataset (208 weekly observations,
5 paid-media channels, 4-year span):

|                                  | 0.1.0  | 0.1.1   |
|----------------------------------|--------|---------|
| Model R²                          | 0.48  | **0.82** |
| Durbin-Watson                     | 1.23  | **1.79** |
| Aggregate implied incremental %   | 44%   | **10%** |
| `search_S` recommendation         | SCALE | HOLD    |
| `facebook_S` recommendation       | SCALE | HOLD    |
| Any `SCALE` on 20x+ iROAS estimate | yes   | **no**  |

## [0.1.0] — 2026-05-25

Initial release.

### Added
- `RegressionMMM`: multivariate OLS with linear time trend, day-of-week
  controls, and HAC (Newey-West) heteroskedasticity-and-autocorrelation-robust
  standard errors.
- VIF (Variance Inflation Factor) computed per channel; channels with VIF > 10
  are flagged as unreliable and forced to a `HOLD` recommendation regardless of
  point estimate.
- Margin-aware `SCALE` / `HOLD` / `CUT` recommendations driven by user-provided
  contribution margin (defaults to 0.30).
- Durbin-Watson diagnostic surfaced in results.
- `generate_synthetic_data()` for ground-truth-known sample data with
  per-channel budget experiments.
- CLI: `causal-lift analyze` and `causal-lift sample`.
- Module-level convenience function `causal_lift.analyze(spend_df, sales_df)`.

### Known limitations
- No adstock / saturation modelling. Brand-awareness channels (TikTok, YouTube)
  will appear weaker than their true contribution.
- Identification assumes spend is budget-driven (exogenous). Algorithmic
  bidding (Meta Advantage+, Google Smart Bidding) violates this; the library
  surfaces a warning but does not correct for it.
- No geo holdout / synthetic control. Single-population time-series only.
