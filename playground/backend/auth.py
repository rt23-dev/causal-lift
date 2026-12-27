"""Magic-link auth helpers.

In dev mode (CAUSAL_LIFT_EMAIL_PROVIDER unset), the magic-link URL is printed
to the server log instead of emailed.  Set RESEND_API_KEY + FROM_EMAIL in
production to send via Resend.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import httpx
from fastapi import Cookie, HTTPException

from . import db

logger = logging.getLogger("playground.auth")

APP_URL = os.getenv("APP_URL", "http://localhost:5173")
EMAIL_PROVIDER = os.getenv("CAUSAL_LIFT_EMAIL_PROVIDER", "console")  # 'console' | 'resend'
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
FROM_EMAIL = os.getenv("FROM_EMAIL", "auth@causal-lift.com")

SESSION_COOKIE = "cl_session"


async def send_magic_link(email: str, token: str) -> None:
    """Deliver the magic-link URL to the given email."""
    # The app page, not /api/auth/verify, which returns JSON.
    link = f"{APP_URL.rstrip('/')}/?token={token}"

    if EMAIL_PROVIDER == "console" or not RESEND_API_KEY:
        # Dev mode — print the link so the developer can click it.
        logger.warning(
            "[MAGIC LINK for %s] %s   (dev mode; set RESEND_API_KEY to email)",
            email, link,
        )
        return

    # Resend (https://resend.com) — single API call, generous free tier.
    body = {
        "from": FROM_EMAIL,
        "to": [email],
        "subject": "Sign in to causal-lift",
        "html": (
            f"<p>Click below to sign in to causal-lift (link expires in 15 minutes):</p>"
            f"<p><a href='{link}'>{link}</a></p>"
            "<p>If you didn't request this, ignore this email.</p>"
        ),
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
            json=body,
        )
        if resp.status_code >= 400:
            logger.error("Resend send failed: %s %s", resp.status_code, resp.text)
            raise HTTPException(500, "Could not send login email. Try again later.")


def require_user(cl_session: Optional[str] = Cookie(default=None)) -> dict:
    """FastAPI dependency: returns the logged-in user or raises 401."""
    if not cl_session:
        raise HTTPException(401, "Not authenticated")
    user = db.user_from_session(cl_session)
    if user is None:
        raise HTTPException(401, "Session expired or invalid")
    return user
