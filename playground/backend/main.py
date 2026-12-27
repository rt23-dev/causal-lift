"""
causal-lift playground — FastAPI backend with auth + persistence.

Stage 2 v1 — a real product:
- Magic-link email auth (Resend in prod, console in dev)
- SQLite persistence on a Fly.io volume (migrate to Postgres later)
- Two workflow types: MMM analysis, geo/SKU holdout (design + analyze)
- Saved experiments, share-by-link, dashboard

All analysis logic lives in `causal_lift`.  This file only handles HTTP,
auth, persistence, and CSV parsing.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
from functools import partial
from io import StringIO
from typing import Any, Optional

import pandas as pd
from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

import causal_lift as cl
from causal_lift import __version__ as causal_lift_version
from causal_lift.data import CSVValidationError, load_sales_csv, load_spend_csv

from . import auth, db

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="causal-lift playground",
    version="0.3.0",
    description=f"Hosted product wrapping causal-lift v{causal_lift_version}",
)


@app.on_event("startup")
def _startup() -> None:
    db.init_schema()


# Data lives under /api so it cannot clash with pages such as /experiments/<id>.
api = APIRouter(prefix="/api")

# ── CORS ──────────────────────────────────────────────────────────────────────
_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000")
ALLOWED_ORIGINS = [o.strip() for o in _origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "PATCH"],
    allow_headers=["Content-Type"],
    allow_credentials=True,
)

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB hard cap
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"
COOKIE_DOMAIN = os.getenv("COOKIE_DOMAIN") or None


# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.3.0", "causal_lift_version": causal_lift_version}


# ── Auth ──────────────────────────────────────────────────────────────────────


class LoginRequest(BaseModel):
    email: EmailStr


@api.post("/auth/request-link")
async def request_link(req: LoginRequest) -> dict:
    """Send a magic link to the given email."""
    token = db.issue_login_token(req.email)
    await auth.send_magic_link(req.email, token)
    return {"ok": True, "message": "Check your email for the sign-in link."}


@api.get("/auth/verify")
def verify_link(token: str, response: Response) -> dict:
    """Validate a magic-link token, create or look up the user, set session cookie."""
    email = db.consume_login_token(token)
    if email is None:
        raise HTTPException(400, "Login link is invalid or expired.")
    user = db.get_or_create_user(email)
    db.update_last_login(user["id"])
    session = db.issue_session(user["id"])
    response.set_cookie(
        key=auth.SESSION_COOKIE,
        value=session,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=db.SESSION_TTL_SECONDS,
        domain=COOKIE_DOMAIN,
    )
    return {"ok": True, "user": {"email": user["email"]}}


@api.post("/auth/logout")
def logout(response: Response, user: dict = Depends(auth.require_user)) -> dict:
    response.delete_cookie(auth.SESSION_COOKIE, domain=COOKIE_DOMAIN)
    return {"ok": True}


@api.get("/auth/me")
def me(user: dict = Depends(auth.require_user)) -> dict:
    return {"user": {"id": user["id"], "email": user["email"]}}


# ── Experiments listing / detail ──────────────────────────────────────────────


@api.get("/experiments")
def list_experiments(user: dict = Depends(auth.require_user)) -> dict:
    return {"experiments": db.list_experiments(user["id"])}


@api.get("/experiments/{exp_id}")
def get_experiment(exp_id: str, cl_session: Optional[str] = Cookie(default=None)) -> dict:
    exp = db.get_experiment(exp_id)
    if exp is None:
        raise HTTPException(404, "Experiment not found")
    # Public share links work without a session
    if exp["is_public"]:
        return {"experiment": exp}
    user = db.user_from_session(cl_session or "") if cl_session else None
    if user is None or user["id"] != exp["user_id"]:
        raise HTTPException(403, "Not authorised to view this experiment")
    return {"experiment": exp}


class PatchExperiment(BaseModel):
    name: Optional[str] = None
    is_public: Optional[bool] = None


@api.patch("/experiments/{exp_id}")
def patch_experiment(
    exp_id: str,
    patch: PatchExperiment,
    user: dict = Depends(auth.require_user),
) -> dict:
    exp = db.get_experiment(exp_id)
    if exp is None or exp["user_id"] != user["id"]:
        raise HTTPException(404, "Experiment not found")
    updated = db.update_experiment(exp_id, name=patch.name, is_public=patch.is_public)
    return {"experiment": updated}


@api.delete("/experiments/{exp_id}")
def delete_experiment(exp_id: str, user: dict = Depends(auth.require_user)) -> dict:
    ok = db.delete_experiment(exp_id, user["id"])
    if not ok:
        raise HTTPException(404, "Experiment not found")
    return {"ok": True}


# ── MMM workflow (existing) ───────────────────────────────────────────────────


async def _read_csv_upload(file: UploadFile, name: str) -> str:
    content = await file.read()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(
            400,
            f"{name} exceeds 10 MB limit ({len(content) / 1_048_576:.1f} MB received).",
        )
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, f"{name} must be UTF-8 encoded text (CSV).") from None


@api.post("/mmm/run")
async def mmm_run(
    spend_file: UploadFile = File(...),
    sales_file: UploadFile = File(...),
    contribution_margin: float = 0.30,
    name: str = "Untitled MMM analysis",
    user: dict = Depends(auth.require_user),
) -> dict:
    """Parse two CSVs, run causal-lift MMM analysis, save the result."""
    spend_text, sales_text = await asyncio.gather(
        _read_csv_upload(spend_file, "spend_file"),
        _read_csv_upload(sales_file, "sales_file"),
    )
    try:
        spend_df = load_spend_csv(StringIO(spend_text))
        sales_df = load_sales_csv(StringIO(sales_text))
    except CSVValidationError as exc:
        raise HTTPException(400, str(exc)) from exc

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            partial(cl.analyze, spend_df, sales_df, contribution_margin),
        )
    except Exception as exc:
        raise HTTPException(500, f"Analysis failed: {exc}") from exc

    payload = {"contribution_margin": contribution_margin, "result": result.to_dict()}
    exp = db.save_experiment(
        user_id=user["id"], name=name, type_="mmm", state="completed", payload=payload,
    )
    return {"experiment": exp}


# ── Holdout workflow (NEW) ────────────────────────────────────────────────────


def _read_panel_csv(text: str, label: str, unit_column: str, family_column: Optional[str]):
    """Parse a holdout CSV. Unit and family labels stay text, so '00123' survives."""
    labels = {unit_column} | ({family_column} if family_column else set())
    try:
        header = pd.read_csv(StringIO(text), nrows=0).columns
        df = pd.read_csv(
            StringIO(text), dtype={c: str for c in header if c.strip().lower() in labels}
        )
    except Exception as exc:
        raise HTTPException(400, f"{label} CSV unparseable: {exc}") from exc
    df.columns = df.columns.str.strip().str.lower()
    required = {"date", "revenue"} | labels
    missing = required - set(df.columns)
    if missing:
        raise HTTPException(
            400,
            f"{label} CSV missing columns: {sorted(missing)}. Required: {sorted(required)}.",
        )
    return df


def _json_safe(value: Any) -> Any:
    """Replace infinities and NaN, which JSON cannot hold, with None."""
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _clean_column(name: Optional[str]) -> Optional[str]:
    return (name or "").strip().lower() or None


class DesignHoldoutRequest(BaseModel):
    name: str = "Untitled holdout"
    n_treated: int = Field(default=3, ge=1, le=20)
    duration_weeks: int = Field(default=4, ge=1, le=52)
    expected_lift_pct: float = Field(default=0.05, ge=0.0, le=1.0)
    significance_level: float = Field(default=0.05, gt=0.0, lt=0.5)
    unit_column: str = Field(
        default="geo",
        description="The categorical unit being randomised: 'geo', 'asin', 'sku', 'store_id', etc.",
    )
    family_column: Optional[str] = Field(
        default=None,
        description="Product family of each unit. Whole families are paused, drawn at "
        "random, and n_treated counts families.",
    )
    treated_units: Optional[list[str]] = None  # explicit override


@api.post("/holdout/design")
async def holdout_design(
    baseline_file: UploadFile = File(...),
    req: str = Form("{}"),
    user: dict = Depends(auth.require_user),
) -> dict:
    """Step 1: pre-experiment design. Returns suggested treated units + power analysis."""
    import json
    try:
        body = DesignHoldoutRequest.model_validate(json.loads(req))
    except Exception as exc:
        raise HTTPException(400, f"Invalid request body: {exc}") from exc

    body.unit_column = _clean_column(body.unit_column) or "geo"
    body.family_column = _clean_column(body.family_column)
    text = await _read_csv_upload(baseline_file, "baseline_file")
    df = _read_panel_csv(text, "Baseline", body.unit_column, body.family_column)

    loop = asyncio.get_event_loop()
    try:
        design = await loop.run_in_executor(
            None,
            partial(
                cl.design_geo_holdout,
                df,
                n_treated=body.n_treated,
                duration_weeks=body.duration_weeks,
                expected_lift_pct=body.expected_lift_pct,
                significance_level=body.significance_level,
                treated_geos=body.treated_units,
                family_column=body.family_column,
                geo_column=body.unit_column,
            ),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Design failed: {exc}") from exc

    payload = {
        "config": body.model_dump(),
        "design": _json_safe(design.to_dict()),
        "baseline_rows": len(df),
    }
    exp = db.save_experiment(
        user_id=user["id"], name=body.name, type_="holdout_design",
        state="designed", payload=payload,
    )
    return {"experiment": exp}


class AnalyzeHoldoutRequest(BaseModel):
    parent_id: str
    pre_period_end: str
    post_period_start: str
    treated_units: list[str]
    spend_change: Optional[float] = None
    unit_column: str = "geo"
    family_column: Optional[str] = None


@api.post("/holdout/analyze")
async def holdout_analyze(
    experiment_file: UploadFile = File(...),
    req: str = Form("{}"),
    user: dict = Depends(auth.require_user),
) -> dict:
    """Step 3: post-experiment analysis. Uploads pre+post data, returns verdict."""
    import json
    try:
        body = AnalyzeHoldoutRequest.model_validate(json.loads(req))
    except Exception as exc:
        raise HTTPException(400, f"Invalid request body: {exc}") from exc

    parent = db.get_experiment(body.parent_id)
    if parent is None or parent["user_id"] != user["id"]:
        raise HTTPException(404, "Parent experiment not found")

    body.unit_column = _clean_column(body.unit_column) or "geo"
    body.family_column = _clean_column(body.family_column)
    text = await _read_csv_upload(experiment_file, "experiment_file")
    df = _read_panel_csv(text, "Experiment", body.unit_column, body.family_column)

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            partial(
                cl.analyze_geo_holdout,
                df,
                treated_geos=body.treated_units,
                pre_period_end=body.pre_period_end,
                post_period_start=body.post_period_start,
                spend_change=body.spend_change,
                family_column=body.family_column,
                geo_column=body.unit_column,
            ),
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"Analysis failed: {exc}") from exc

    payload = {
        "config": body.model_dump(),
        "result": _json_safe(result.to_dict()),
        "experiment_rows": len(df),
    }
    exp = db.save_experiment(
        user_id=user["id"], name=parent["name"] + " — result",
        type_="holdout_result", state="completed", payload=payload,
        parent_id=parent["id"],
    )
    return {"experiment": exp}


# ── Sample data (used to populate the UI on first run) ────────────────────────


@api.get("/sample/holdout-baseline")
def sample_holdout_baseline() -> dict:
    """Synthetic baseline data for the "Try with sample data" flow."""
    import numpy as np
    rng = np.random.default_rng(11)
    n_weeks = 26
    dates = pd.date_range("2025-01-06", periods=n_weeks, freq="W-MON")
    trend = 220_000 + np.arange(n_weeks) * 1_800 + rng.normal(0, 6_000, n_weeks)
    dmas = ["NYC", "LAX", "CHI", "DFW", "PHX", "ATL", "SEA", "MIA", "BOS", "DEN"]
    rows = []
    for dma in dmas:
        size = rng.uniform(0.5, 1.6)
        noise = rng.normal(0, 8_000, n_weeks)
        rev = (trend * size + noise).clip(30_000, None)
        for i, d in enumerate(dates):
            rows.append({
                "date": d.strftime("%Y-%m-%d"),
                "geo": dma,
                "revenue": round(float(rev[i]), 2),
            })
    return {"rows": rows, "unit_column": "geo"}


app.include_router(api)


# ── Serve the built React app from /  ────────────────────────────────────────
# Static files only mount when the built bundle exists (production / docker).
# In dev, the Vite dev server runs on a different port.

_FRONTEND_DIST = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
_FRONTEND_DIST = os.path.normpath(_FRONTEND_DIST)
if os.path.isdir(_FRONTEND_DIST):
    app.mount(
        "/assets",
        StaticFiles(directory=os.path.join(_FRONTEND_DIST, "assets")),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        # Any path the API didn't match falls through to index.html so the
        # React router can handle client-side navigation.
        if full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        return FileResponse(os.path.join(_FRONTEND_DIST, "index.html"))
