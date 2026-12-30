"""Manage sign-in accounts from the command line (docs/security_plan.md, step 2). Run from api/.

    python -m app.users create you@example.com --role admin   # asks for the password twice, shows nothing
    python -m app.users create tester@firm.com                # an analyst
    python -m app.users list
    python -m app.users disable tester@firm.com               # signs them out everywhere; keeps their firms private
    python -m app.users enable tester@firm.com
    python -m app.users set-password tester@firm.com          # cancels every token they had

There is no delete: a user's firms would otherwise lose their owner. Disable the account instead.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import security
from app.auth import ROLES, normalize_email
from app.models import Firm, User


class UserError(Exception):
    pass


def check_new_email(session: Session, email: str) -> str:
    """The email, tidied, if it can have a new account; UserError otherwise."""
    email = normalize_email(email)
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise UserError(f"{email!r} doesn't look like an email address")
    if session.scalar(select(User).where(User.email == email)):
        raise UserError(f"{email} already has an account")
    return email


def create_user(session: Session, email: str, password: str, role: str = "analyst") -> User:
    if role not in ROLES:
        raise UserError(f"Role must be one of {', '.join(ROLES)}")
    email = check_new_email(session, email)
    try:
        user = User(email=email, password_hash=security.hash_password(password), role=role, active=True)
    except ValueError as exc:
        raise UserError(str(exc)) from None
    session.add(user)
    session.flush()
    return user


def find(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise UserError(f"No account for {email}")
    return user


def set_active(session: Session, email: str, active: bool) -> User:
    user = find(session, email)
    user.active = active
    return user


def set_password(session: Session, email: str, password: str) -> User:
    user = find(session, email)
    try:
        user.password_hash = security.hash_password(password)  # a new hash: every old token stops working
    except ValueError as exc:
        raise UserError(str(exc)) from None
    return user


def listing(session: Session) -> list[str]:
    owned = dict(session.execute(select(Firm.owner_id, func.count()).group_by(Firm.owner_id)).all())
    rows = []
    for u in session.scalars(select(User).order_by(User.email)):
        rows.append(f"{u.email:40} {u.role:8} {'active' if u.active else 'disabled':9} "
                    f"{owned.get(u.id, 0)} firm(s)")
    return rows


def ask_password(prompt: Callable[[str], str] = getpass.getpass) -> str:
    first = prompt(f"Password (at least {security.MIN_PASSWORD_LENGTH} characters): ")
    if prompt("Again: ") != first:
        raise UserError("The two passwords don't match")
    return first


def main(argv: list[str] | None = None, prompt: Callable[[str], str] = getpass.getpass) -> int:
    from app.database import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="make an account")
    create.add_argument("email")
    create.add_argument("--role", choices=ROLES, default="analyst")
    sub.add_parser("list", help="every account")
    for name in ("disable", "enable", "set-password"):
        sub.add_parser(name).add_argument("email")
    args = parser.parse_args(argv)

    with SessionLocal() as session:
        try:
            if args.command == "create":
                check_new_email(session, args.email)  # before asking for a password, not after
                user = create_user(session, args.email, ask_password(prompt), args.role)
                message = f"Created {user.email} ({user.role})"
            elif args.command == "list":
                print("\n".join(listing(session)) or "No accounts yet")
                return 0
            elif args.command == "set-password":
                find(session, args.email)  # the account must exist before a password is asked for
                user = set_password(session, args.email, ask_password(prompt))
                message = f"New password set for {user.email}; their old sign-ins no longer work"
            else:
                user = set_active(session, args.email, args.command == "enable")
                message = f"{user.email} is now {'active' if user.active else 'disabled'}"
        except UserError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        session.commit()
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
