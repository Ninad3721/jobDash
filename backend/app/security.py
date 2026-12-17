import base64
import hashlib
import secrets
import time
from collections import defaultdict
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from . import config
from .db import get_db
from .models import ApiToken, LoginSession, User, now

COOKIE = "jobdash_session"
SESSION_DAYS = 30
_hasher = PasswordHasher()
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(config.SECRET_KEY.encode()).digest()))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


# Verified against when the username is unknown, so timing doesn't reveal which names exist.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(user: User | None, password: str) -> bool:
    try:
        ok = _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except VerificationError:
        return False
    return ok and user is not None


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet.decrypt(value.encode()).decode()


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.query(LoginSession).filter(LoginSession.expires_at < now()).delete()
    db.add(LoginSession(token_hash=digest(token), user_id=user.id, expires_at=now() + timedelta(days=SESSION_DAYS)))
    db.commit()
    return token


def require_user(
    request: Request, db: Session = Depends(get_db), x_jobdash: str | None = Header(default=None)
) -> User:
    # A custom header can't be sent cross-site without CORS approval, which this app never gives.
    if request.method not in ("GET", "HEAD") and x_jobdash != "1":
        raise HTTPException(403, "Missing request header")
    token = request.cookies.get(COOKIE)
    session = db.get(LoginSession, digest(token)) if token else None
    if not session or session.expires_at < now():
        raise HTTPException(401, "Please sign in")
    return db.get(User, session.user_id)


def require_token(kind: str):
    def check(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> ApiToken:
        token = authorization.removeprefix("Bearer ").strip()
        row = db.query(ApiToken).filter_by(token_hash=digest(token), kind=kind).first() if token else None
        if not row:
            raise HTTPException(401, "Invalid or revoked token")
        row.last_used_at = now()
        db.commit()
        return row

    return check


class RateLimit:
    """Small in-memory limiter. The API runs as one process, so this is enough."""

    def __init__(self, limit: int, seconds: int):
        self.limit, self.seconds, self.hits = limit, seconds, defaultdict(list)

    def check(self, key: str):
        cutoff = time.monotonic() - self.seconds
        self.hits[key] = [t for t in self.hits[key] if t > cutoff]
        if len(self.hits[key]) >= self.limit:
            raise HTTPException(429, "Too many attempts. Please wait a few minutes.")
        self.hits[key].append(time.monotonic())


login_limit = RateLimit(8, 300)
