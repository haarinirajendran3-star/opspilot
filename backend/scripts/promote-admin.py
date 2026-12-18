#!/usr/bin/env python3
"""Promote one existing OpsPilot account to administrator for initial setup."""
import os
import sys

from sqlalchemy import select

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.db.session import SessionLocal  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402

email = os.environ.get("OPSPILOT_ADMIN_EMAIL", "").strip().lower()
if not email:
    raise SystemExit("Set OPSPILOT_ADMIN_EMAIL to the exact existing account email.")

with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise SystemExit(f"No account found for {email}; register it before promotion.")
    user.role = UserRole.ADMIN
    user.is_active = True
    db.commit()
    print(f"Promoted {email} to active administrator.")
