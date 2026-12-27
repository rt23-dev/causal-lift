"""
Holdout endpoints, called the way the frontend calls them.

    pip install pytest -r playground/backend/requirements.txt
    python -m pytest playground/tests
"""

import json
import os
import tempfile

import numpy as np
import pandas as pd
import pytest

os.environ["CAUSAL_LIFT_DB"] = os.path.join(tempfile.mkdtemp(), "test.sqlite")

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from playground.backend import auth, db, main  # noqa: E402

PRE, POST = 20, 4
DATES = pd.date_range("2025-01-06", periods=PRE + POST, freq="W-MON").strftime("%Y-%m-%d")


@pytest.fixture(scope="module")
def client():
    with TestClient(main.app) as c:
        user = db.get_or_create_user("test@example.com")
        main.app.dependency_overrides[auth.require_user] = lambda: user
        c.cookies.set(auth.SESSION_COOKIE, db.issue_session(user["id"]))
        yield c
        main.app.dependency_overrides.clear()


def make_data(n_families: int = 8) -> pd.DataFrame:
    """Two SKUs per family, with leading zeros. Family names are capitalised."""
    rng = np.random.default_rng(0)
    rows = [
        {"Date": d, "SKU": f"00{f}{i}", "Family": f"Fam{f}", "Revenue": 50_000 * rng.normal(1, 0.03)}
        for d in DATES for f in range(n_families) for i in range(2)
    ]
    return pd.DataFrame(rows)


def design(client, data: pd.DataFrame, **config):
    return client.post(
        "/api/holdout/design",
        files={"baseline_file": ("b.csv", data[data["Date"] < DATES[PRE]].to_csv(index=False))},
        data={"req": json.dumps({"unit_column": "sku", **config})},
    )


def analyze(client, data: pd.DataFrame, parent: dict, **config):
    body = {
        "parent_id": parent["id"], "unit_column": "sku",
        "pre_period_end": DATES[PRE - 1], "post_period_start": DATES[PRE],
        "treated_units": parent["payload"]["design"]["treated_geos"], **config,
    }
    return client.post(
        "/api/holdout/analyze",
        files={"experiment_file": ("e.csv", data.to_csv(index=False))},
        data={"req": json.dumps(body)},
    )


def test_family_test_from_design_to_result(client):
    data = make_data()
    response = design(client, data, family_column="Family", n_treated=2, name="Families")
    assert response.status_code == 200, response.text
    parent = response.json()["experiment"]
    plan = parent["payload"]["design"]
    assert parent["name"] == "Families"
    assert len(plan["treated_families"]) == 2 and len(plan["treated_geos"]) == 4
    assert all(sku.startswith("00") for sku in plan["treated_geos"])
    assert plan["assignment"] == "random"

    # Each paused SKU loses 30%; its sibling picks up half, so the family loses 15%.
    test_weeks = data["Date"] >= DATES[PRE]
    data.loc[test_weeks & data["SKU"].isin(plan["treated_geos"]), "Revenue"] *= 0.85
    response = analyze(client, data, parent, family_column="family", spend_change=-60_000)
    assert response.status_code == 200, response.text
    result = response.json()["experiment"]["payload"]["result"]
    assert result["treated_families"] == plan["treated_families"]
    assert result["measured_lift_pct"] == pytest.approx(-0.15, abs=0.03)
    assert result["verdict"] == "NEGATIVE_LIFT"


def test_products_without_families_still_work_and_warn(client):
    response = design(client, make_data(), family_column="", n_treated=3)
    plan = response.json()["experiment"]["payload"]["design"]
    assert plan["treated_families"] is None
    assert any("family_column" in w for w in plan["warnings"])


def test_missing_family_column_is_named(client):
    response = design(client, make_data().drop(columns="Family"), family_column="family")
    assert response.status_code == 400
    assert "family" in response.json()["detail"]


def test_too_many_families_is_a_readable_error(client):
    response = design(client, make_data(), family_column="family", n_treated=8)
    assert response.status_code == 400
    assert "total families" in response.json()["detail"]


def test_untestable_design_can_be_saved_and_reopened(client):
    """Two families give an infinite detectable effect and no interval, which JSON cannot hold."""
    data = make_data(n_families=2)
    response = design(client, data, family_column="family", n_treated=1)
    assert response.status_code == 200, response.text
    parent = response.json()["experiment"]
    assert parent["payload"]["design"]["minimum_detectable_effect"] is None
    result = analyze(client, data, parent, family_column="family").json()["experiment"]
    assert result["payload"]["result"]["confidence_interval"] == [None, None]
    assert client.get(f"/api/experiments/{result['id']}").status_code == 200


def test_private_experiments_open_only_for_their_owner(client):
    exp = design(client, make_data(), family_column="family", n_treated=2).json()["experiment"]
    assert client.get(f"/api/experiments/{exp['id']}").status_code == 200
    stranger = TestClient(main.app)
    assert stranger.get(f"/api/experiments/{exp['id']}").status_code == 403


def test_sign_in_link_opens_the_app_not_the_api(client, caplog):
    client.post("/api/auth/request-link", json={"email": "test@example.com"})
    link = caplog.text.split("] ")[-1].split()[0]
    assert link.startswith(f"{auth.APP_URL}/?token=")
    token = link.split("token=")[1]
    # A separate client, so this sign-in leaves the shared session alone.
    assert TestClient(main.app).get("/api/auth/verify", params={"token": token}).status_code == 200


def test_api_routes_cannot_shadow_app_pages():
    paths = {r.path for r in main.app.routes if isinstance(r, APIRoute)}
    pages = {p for p in paths if not p.startswith("/api/")}
    assert pages <= {"/health", "/{full_path:path}"}
    assert "/api/experiments/{exp_id}" in paths
