import hashlib
import hmac
import secrets
from fastapi import Request
from sqlalchemy import func
from sqlmodel import Session, select
from .config import (
    ADMIN_USERNAME,
    ADMIN_SALT,
    ADMIN_PASSWORD_HASH,
    ADMIN_PASSWORD,
    SUPERADMIN_USERNAME,
    SUPERADMIN_SALT,
    SUPERADMIN_PASSWORD_HASH,
    SUPERADMIN_PASSWORD,
)
from .models import Staff

PASSWORD_ITERATIONS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), PASSWORD_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, rounds, salt, expected = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(rounds)
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def _matches(password: str, plain: str, salt: str, digest: str) -> bool:
    if plain:
        return password == plain
    h = hashlib.sha256((salt + password).encode()).hexdigest()
    return h == digest


def authenticate_user(username: str, password: str, session: Session) -> str | None:
    u = username.strip()
    if u == SUPERADMIN_USERNAME and _matches(password, SUPERADMIN_PASSWORD, SUPERADMIN_SALT, SUPERADMIN_PASSWORD_HASH):
        return "superadmin"
    if u == ADMIN_USERNAME and _matches(password, ADMIN_PASSWORD, ADMIN_SALT, ADMIN_PASSWORD_HASH):
        return "admin"
    staff = session.exec(select(Staff).where(func.lower(Staff.email) == u.casefold())).first()
    if not staff:
        staff = session.exec(select(Staff).where(func.lower(Staff.display) == u.casefold())).first()
    if staff and staff.password_hash and verify_password(password, staff.password_hash):
        return staff.role
    return None


def current_role(request: Request) -> str:
    return str(request.session.get("role") or "")


def is_superadmin(request: Request) -> bool:
    return current_role(request) == "superadmin"


def can_view_requests(request: Request) -> bool:
    return current_role(request) in {"admin", "superadmin"}


def is_admin(request: Request) -> bool:
    return can_view_requests(request)


def can_manage_incidents(request: Request) -> bool:
    return current_role(request) in {"property_officer", "admin", "superadmin"}
