import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import config, security
from ..db import get_db
from ..models import ApiToken, LoginSession, User

router = APIRouter(prefix="/api/auth")


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


class Setup(Login):
    token: str = Field(max_length=200)


class Change(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)


def _sign_in(response: Response, db: Session, user: User):
    response.set_cookie(
        security.COOKIE, security.new_session(db, user), max_age=security.SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=config.COOKIE_SECURE, path="/",
    )
    return {"username": user.username}


def _header(request: Request):
    if request.headers.get("x-jobdash") != "1":
        raise HTTPException(403, "Missing request header")


@router.get("/state")
def state(request: Request, db: Session = Depends(get_db)):
    try:
        user = security.require_user(request, db, None)
    except HTTPException:
        user = None
    return {"needs_setup": db.query(User).count() == 0, "username": user.username if user else None}


@router.post("/setup", dependencies=[Depends(_header)])
def setup(body: Setup, request: Request, response: Response, db: Session = Depends(get_db)):
    security.login_limit.check(request.client.host)
    db.execute(text("select pg_advisory_xact_lock(4243)"))
    if db.query(User).count():
        raise HTTPException(409, "An account already exists. Please sign in.")
    if not secrets.compare_digest(body.token.strip().encode(), config.SETUP_TOKEN.encode()):
        raise HTTPException(403, "That setup code is not right")
    if len(body.password) < 10 or not re.search(r"\S", body.username):
        raise HTTPException(422, "Choose a username and a password of at least 10 characters")
    user = User(username=body.username.strip(), password_hash=security.hash_password(body.password))
    db.add(user)
    db.flush()
    return _sign_in(response, db, user)


@router.post("/login", dependencies=[Depends(_header)])
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    security.login_limit.check(request.client.host)
    user = db.query(User).filter_by(username=body.username.strip()).first()
    if not security.verify_password(user, body.password):
        raise HTTPException(401, "Wrong username or password")
    return _sign_in(response, db, user)


@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(security.require_user), db: Session = Depends(get_db)):
    db.query(LoginSession).filter_by(token_hash=security.digest(request.cookies[security.COOKIE])).delete()
    db.commit()
    response.delete_cookie(security.COOKIE, path="/")


@router.post("/password")
def password(body: Change, response: Response, user: User = Depends(security.require_user), db: Session = Depends(get_db)):
    if not security.verify_password(user, body.current):
        raise HTTPException(403, "Your current password is not right")
    user.password_hash = security.hash_password(body.new)
    db.query(LoginSession).filter_by(user_id=user.id).delete()  # signs out every other device
    return _sign_in(response, db, user)


@router.get("/tokens")
def tokens(user: User = Depends(security.require_user), db: Session = Depends(get_db)):
    return [{"kind": t.kind, "created_at": t.created_at, "last_used_at": t.last_used_at} for t in db.query(ApiToken).order_by(ApiToken.id)]


@router.post("/tokens/{kind}")
def create_token(kind: str, user: User = Depends(security.require_user), db: Session = Depends(get_db)):
    if kind not in ("claude", "hermes"):
        raise HTTPException(404)
    token = f"jd_{kind}_{secrets.token_urlsafe(32)}"
    db.query(ApiToken).filter_by(kind=kind).delete()  # one per helper; a new one replaces the old
    db.add(ApiToken(kind=kind, token_hash=security.digest(token)))
    db.commit()
    return {"token": token}


@router.delete("/tokens/{kind}")
def revoke_token(kind: str, user: User = Depends(security.require_user), db: Session = Depends(get_db)):
    db.query(ApiToken).filter_by(kind=kind).delete()
    db.commit()
