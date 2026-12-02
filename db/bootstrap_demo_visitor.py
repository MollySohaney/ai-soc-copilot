"""Purpose: Provision the passwordless read-only identity used by public demo visitors."""

from __future__ import annotations

import secrets

from sqlalchemy.orm import Session

from backend.security.auth import create_user
from db.models import RoleEnum, User
from db.session import SessionLocal

PUBLIC_DEMO_USERNAME = "demo-visitor"


def ensure_demo_visitor(db: Session) -> tuple[User, bool]:
    """Create the public viewer account once with an unshared random password."""
    existing = db.query(User).filter_by(username=PUBLIC_DEMO_USERNAME).one_or_none()
    if existing is not None:
        if not existing.is_active or existing.role != RoleEnum.VIEWER:
            raise ValueError(
                f"Reserved account '{PUBLIC_DEMO_USERNAME}' must remain an active viewer."
            )
        return existing, False

    user, created = create_user(
        db,
        username=PUBLIC_DEMO_USERNAME,
        password=secrets.token_urlsafe(32),
        role=RoleEnum.VIEWER,
    )
    if not created or user.role != RoleEnum.VIEWER or not user.is_active:
        raise ValueError(f"Could not safely provision '{PUBLIC_DEMO_USERNAME}'.")
    db.commit()
    return user, True


def main() -> int:
    """Provision the public demo identity without printing its unusable password."""
    with SessionLocal() as db:
        _, created = ensure_demo_visitor(db)
    message = "Created" if created else "Already ready"
    print(f"{message}: public visitor access is read-only (username: {PUBLIC_DEMO_USERNAME}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
