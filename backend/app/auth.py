import hashlib
import os
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .db import database, now
from .models import AuthToken, Branch, Staff, User

Db = Annotated[Session, Depends(database)]
COOKIE = "dinepilot_session"
PASSWORDS = PasswordHasher()
STAFF_ROLES = {"manager", "waiter", "cleaner", "receptionist"}
MANAGERS = {"owner", "manager", "platform_admin"}
FRONT_DESK = MANAGERS | {"receptionist"}


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def token(db, user_id, purpose, lifespan):
    secret = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            digest=digest(secret),
            user_id=user_id,
            purpose=purpose,
            expires_at=now() + lifespan,
        )
    )
    return secret


def login_cookie(db, user, response: Response, secure=False):
    secret = token(db, user.id, "session", timedelta(days=7))
    response.set_cookie(
        COOKIE,
        secret,
        httponly=True,
        samesite="lax",
        secure=secure or os.getenv("SECURE_COOKIES") == "1",
        max_age=604800,
    )


def request_secure(request):
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
    )


def lookup_user(db, secret):
    if not secret:
        return None
    record = db.get(AuthToken, digest(secret))
    if record and record.purpose == "session" and record.expires_at > now():
        return db.get(User, record.user_id)
    return None


def current_user(request: Request, db: Db):
    user = lookup_user(db, request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Sign in to continue.")
    return user


Actor = Annotated[User, Depends(current_user)]


def memberships(db, user):
    return list(db.scalars(select(Staff).where(Staff.user_id == user.id)))


def branch_access(db, user, branch_id, roles=None, lock=False):
    query = select(Branch).where(Branch.id == branch_id)
    branch = db.scalar(query)
    if branch is None:
        raise HTTPException(404, "Branch not found.")
    matching = [
        member
        for member in memberships(db, user)
        if member.restaurant_id == branch.restaurant_id
        and member.branch_id in {None, branch_id}
    ]
    if user.platform_admin:
        role, member = "platform_admin", None
    elif matching:
        member = next((item for item in matching if item.role == "owner"), matching[0])
        role = member.role
    else:
        raise HTTPException(404, "Branch not found.")
    if roles and role not in roles:
        raise HTTPException(403, "Your role does not allow this action.")
    if lock:
        lock_branch(db, branch_id)
        db.refresh(branch)
    return branch, role, member


def check_password(stored, password):
    try:
        return PASSWORDS.verify(stored, password)
    except VerificationError:
        return False


def lock_branch(db, branch_id):
    if db.bind.dialect.name == "sqlite":
        db.execute(
            update(Branch).where(Branch.id == branch_id).values(name=Branch.name)
        )
    else:
        db.execute(select(Branch.id).where(Branch.id == branch_id).with_for_update())
