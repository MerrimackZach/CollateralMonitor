"""Sign-in and who may see what (docs/security_plan.md, step 2).

Every endpoint except /health, /auth/login and the API docs needs a token: "Authorization: Bearer <token>".

Who may see what:
- An admin sees and changes everything, approves assumption versions and runs the MDL Refresh.
- An analyst sees their own firms and the synthetic demo firms. They change only their own firms: the demo
  firms are read-only to them (screening a case saves nothing, so it is allowed).
- A firm someone may not see answers 404, exactly like a firm that doesn't exist, so nobody can learn which
  firm ids are in use.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app import audit, security
from app.deps import SessionDep
from app.models import Firm, User
from app.settings import auth_secret

ADMIN, ANALYST = "admin", "analyst"
ROLES = (ADMIN, ANALYST)
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
READ_ONLY_POSTS = ("/screen",)  # POSTs that save nothing: allowed on firms a user can only read

bearer = HTTPBearer(auto_error=False)
limiter = security.LoginLimiter()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def current_user(session: SessionDep,
                 credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> User:
    """The signed-in user, from the request's token; 401 when there is none or it is no good."""
    if credentials is None:
        raise _unauthorized("Sign in first")
    try:
        claims = security.read_token(credentials.credentials, auth_secret())
    except security.InvalidToken:
        raise _unauthorized("Your sign-in has expired or is not valid; sign in again") from None
    user = session.get(User, claims.user_id)
    if user is None or not user.active or security.fingerprint(user.password_hash) != claims.password_fingerprint:
        raise _unauthorized("Your sign-in has expired or is not valid; sign in again")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != ADMIN:
        raise HTTPException(status_code=403, detail="Only an admin can do this")
    return user


def can_see(user: User, firm: Firm) -> bool:
    return user.role == ADMIN or firm.owner_id is None or firm.owner_id == user.id


def can_change(user: User, firm: Firm) -> bool:
    return user.role == ADMIN or firm.owner_id == user.id


def visible_firms(user: User) -> Select:
    """select(Firm) limited to the firms this user may see."""
    query = select(Firm)
    if user.role != ADMIN:
        query = query.where(or_(Firm.owner_id.is_(None), Firm.owner_id == user.id))
    return query


def visible_firm_names(session: Session, user: User) -> list[str]:
    return list(session.scalars(visible_firms(user).with_only_columns(Firm.name).order_by(Firm.name)))


def check_firm_access(request: Request, user: CurrentUser, session: SessionDep) -> None:
    """For any address with a {firm_id} in it: hide firms the user may not see, and stop changes to firms they
    may only read. Runs before the endpoint, for every router (app/main.py)."""
    raw = request.path_params.get("firm_id") or request.query_params.get("firm_id")  # the MDL tracker uses ?firm_id=
    if raw is None or not str(raw).isdigit():
        return  # no firm in the address, or not a number (the endpoint answers 422)
    firm = session.get(Firm, int(raw))
    if firm is None:
        return  # the endpoint answers its own 404
    writing = request.method not in READ_METHODS and not request.url.path.endswith(READ_ONLY_POSTS)
    action = "change" if writing else "read"

    def log(outcome: str) -> None:
        audit.record(user.email, action, outcome, user_id=user.id, firm_id=firm.id,
                     detail=f"{request.method} {request.url.path}")

    if not can_see(user, firm):
        log("denied")
        raise HTTPException(status_code=404, detail=f"Firm {raw} not found")
    if writing and not can_change(user, firm):
        log("denied")
        raise HTTPException(status_code=403, detail="The demo firms are read-only; create your own firm to edit")
    log("allowed")


# ---------- the sign-in endpoints ----------

router = APIRouter(prefix="/auth", tags=["sign-in"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: int
    email: str
    role: Literal["admin", "analyst"]


class TokenOut(BaseModel):
    token: str
    expires_at: datetime
    user: UserOut


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, role=user.role)


def normalize_email(email: str) -> str:
    return email.strip().lower()


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, session: SessionDep) -> TokenOut:
    """Trade an email and password for a token that lasts 8 hours."""
    email = normalize_email(body.email)
    wait = limiter.wait_seconds(email)
    if wait:
        audit.record(email, "sign-in", "paused")
        minutes = max(1, round(wait / 60))
        raise HTTPException(
            status_code=429, headers={"Retry-After": str(wait)},
            detail=f"Sign-in is paused for this email for about {minutes} minute{'s' * (minutes != 1)} after "
                   "5 failed attempts. Until then even the right password is refused.")
    user = session.scalar(select(User).where(User.email == email))
    # Check a password even for an unknown email, so both take the same time.
    ok = security.verify_password(body.password, user.password_hash if user else security.DUMMY_HASH)
    if user is None or not ok or not user.active:
        limiter.failed(email)
        audit.record(email, "sign-in", "failed", user_id=user.id if user else None)
        raise _unauthorized("Wrong email or password")  # the same words either way
    limiter.succeeded(email)
    audit.record(email, "sign-in", "allowed", user_id=user.id)
    token, expires = security.make_token(user.id, user.password_hash, auth_secret())
    return TokenOut(token=token, expires_at=datetime.fromtimestamp(expires, UTC), user=_user_out(user))


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return _user_out(user)
