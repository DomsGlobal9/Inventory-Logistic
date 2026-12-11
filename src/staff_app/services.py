"""Signing in to the Logistics admin page, and the people who may.

- An owner may do everything. Staff do the daily work: they see wallets and cannot change them.
- Five wrong passwords for one email from one address, and that pair waits; fifty from anywhere, and the
  email waits. (One address alone cannot lock the real person out.)
- A sign-in lasts twelve hours. Signing out, a new password or being switched off ends it at once: every
  call looks the sign-in up in the database.
- The first account comes from STAFF_FIRST_EMAIL and STAFF_FIRST_PASSWORD on the server.
"""
import asyncio
import logging
import math
import re
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from src.config.env_config import settings
from src.core.db import get_engine
from src.core.rate_limit import RateLimiter
from src.inventory_app.repository import _row, utcnow
from src.staff_app.models import staff_sessions as sessions, staff_users as users
from src.staff_app.passwords import hash_password, new_token, password_ok, temporary_password, token_hash
from src.staff_app.schemas import EMAIL

logger = logging.getLogger(__name__)

SIGN_IN_HOURS = 12
MIN_PASSWORD = 12
TRIES, TRIES_ANYWHERE, TRIES_WINDOW_SECONDS = 5, 50, 15 * 60
OWNER, STAFF = "owner", "staff"


class StaffError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def signature(person: Dict[str, Any]) -> str:
    """How a person is written next to what they did."""
    return f"{person['name']} ({person['email']})"[:200]


class StaffService:
    def __init__(self):
        self.tries = RateLimiter(TRIES, TRIES_WINDOW_SECONDS)
        self.tries_anywhere = RateLimiter(TRIES_ANYWHERE, TRIES_WINDOW_SECONDS)
        self._one_at_a_time = asyncio.Lock()

    # ================= Signing in and out =================

    def _count_try(self, email: str, ip: str) -> None:
        """Counted before the password is looked at, so many tries at once count too."""
        wait = self.tries.hit(f"{email}|{ip}") or self.tries_anywhere.hit(email)
        if wait:
            logger.warning("Sign-in for %s from %s has to wait: too many wrong passwords", email, ip)
            minutes = max(1, math.ceil(wait / 60))
            raise StaffError(429, f"Too many wrong tries. Try again in {minutes} minute{'' if minutes == 1 else 's'}.")

    def _forget_tries(self, email: str, ip: str) -> None:
        self.tries.forget(f"{email}|{ip}")
        self.tries_anywhere.forget(email)

    async def sign_in(self, email: str, password: str, ip: str) -> Tuple[str, Dict[str, Any], Any]:
        email = email.strip().lower()
        self._count_try(email, ip)
        person = await self._one(users.c.email == email)
        if not await password_ok(password, person and person["password_hash"]) or not person["active"]:
            logger.warning("Refused a sign-in for %s from %s", email, ip)
            raise StaffError(401, "The email or the password is not right.")
        self._forget_tries(email, ip)
        token, now = new_token(), utcnow()
        expires = now + timedelta(hours=SIGN_IN_HOURS)
        async with get_engine().begin() as conn:
            await conn.execute(delete(sessions).where(sessions.c.expires_at < now))
            await conn.execute(sessions.insert().values(token_hash=token_hash(token), user_id=person["id"], created_at=now, expires_at=expires))
            await conn.execute(update(users).where(users.c.id == person["id"]).values(last_sign_in_at=now))
        logger.info("%s signed in", email)
        return token, {**person, "last_sign_in_at": now}, expires

    async def who(self, token: str) -> Optional[Dict[str, Any]]:
        """The person behind a sign-in, or None: ended, unknown, or switched off since."""
        query = select(users).join(sessions, sessions.c.user_id == users.c.id).where(and_(
            sessions.c.token_hash == token_hash(token), sessions.c.expires_at > utcnow(), users.c.active.is_(True)))
        async with get_engine().connect() as conn:
            return _row((await conn.execute(query)).first())

    async def sign_out(self, token: str) -> None:
        async with get_engine().begin() as conn:
            await conn.execute(delete(sessions).where(sessions.c.token_hash == token_hash(token)))

    async def change_password(self, person: Dict[str, Any], token: str, current: str, new: str, ip: str) -> Dict[str, Any]:
        self._count_try(person["email"], ip)
        if not await password_ok(current, person["password_hash"]):
            raise StaffError(400, "Your current password is not right.")
        self._forget_tries(person["email"], ip)
        if new == current:
            raise StaffError(400, "Choose a password you have not used here before.")
        if new.strip().lower() in (person["email"], person["email"].split("@")[0], person["name"].lower()):
            raise StaffError(400, "Your name or email is too easy to guess. Choose another password.")
        kept = await hash_password(new)
        async with get_engine().begin() as conn:
            await conn.execute(update(users).where(users.c.id == person["id"]).values(
                password_hash=kept, must_change_password=False, updated_at=utcnow()))
            # Whoever else was signed in with the old password is out; this browser stays.
            await conn.execute(delete(sessions).where(and_(sessions.c.user_id == person["id"], sessions.c.token_hash != token_hash(token))))
        return await self._one(users.c.id == person["id"])

    # ================= The people (owners only) =================

    async def _one(self, where) -> Optional[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return _row((await conn.execute(select(users).where(where))).first())

    async def any_account(self) -> bool:
        async with get_engine().connect() as conn:
            return (await conn.execute(select(users.c.id).limit(1))).first() is not None

    async def people(self) -> List[Dict[str, Any]]:
        async with get_engine().connect() as conn:
            return [_row(r) for r in await conn.execute(select(users).order_by(users.c.active.desc(), func.lower(users.c.name)))]

    async def add(self, email: str, name: str, role: str, by: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
        email, password, now = email.strip().lower(), temporary_password(), utcnow()
        kept = await hash_password(password)
        try:
            async with get_engine().begin() as conn:
                done = await conn.execute(users.insert().values(
                    email=email, name=name, role=role, active=True, password_hash=kept, must_change_password=True,
                    created_by=signature(by), created_at=now, updated_at=now))
        except IntegrityError as exc:
            raise StaffError(409, f"{email} has an account already.") from exc
        logger.info("%s added %s as %s", by["email"], email, role)
        return await self._one(users.c.id == done.inserted_primary_key[0]), password

    async def change(self, person_id: int, changes: Dict[str, Any], by: Dict[str, Any]) -> Dict[str, Any]:
        # Two owners must not remove each other at the same moment: one change at a time in this server, and
        # every owner's row locked first against another copy of it (SQLite has no such locks).
        async with self._one_at_a_time, get_engine().begin() as conn:
            owners = [r.id for r in await conn.execute(select(users.c.id).where(
                and_(users.c.role == OWNER, users.c.active.is_(True))).order_by(users.c.id).with_for_update())]
            person = _row((await conn.execute(select(users).where(users.c.id == person_id).with_for_update())).first())
            if person is None:
                raise StaffError(404, "No such person.")
            loses = changes.get("active") is False or changes.get("role") == STAFF
            if loses and person_id == by["id"]:
                raise StaffError(409, "You cannot switch yourself off or take your own rights away. Ask another owner.")
            if loses and owners == [person_id]:
                raise StaffError(409, "This is the only owner. Make someone else an owner first.")
            if changes:
                await conn.execute(update(users).where(users.c.id == person_id).values(updated_at=utcnow(), **changes))
            if changes.get("active") is False:
                await conn.execute(delete(sessions).where(sessions.c.user_id == person_id))
        logger.info("%s changed %s: %s", by["email"], person["email"], changes)
        return await self._one(users.c.id == person_id)

    async def reset_password(self, person_id: int, by: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
        if person_id == by["id"]:
            raise StaffError(409, "Change your own password with Change password.")
        person = await self._one(users.c.id == person_id)
        if person is None:
            raise StaffError(404, "No such person.")
        password = temporary_password()
        await self._set_password(person_id, await hash_password(password))
        logger.info("%s gave %s a new password", by["email"], person["email"])
        return await self._one(users.c.id == person_id), password

    @staticmethod
    async def _set_password(person_id: int, kept: str, **more: Any) -> None:
        async with get_engine().begin() as conn:
            await conn.execute(update(users).where(users.c.id == person_id).values(
                password_hash=kept, must_change_password=True, updated_at=utcnow(), **more))
            await conn.execute(delete(sessions).where(sessions.c.user_id == person_id))

    # ================= The first account =================

    async def first_owner(self) -> None:
        """At startup. Makes the account of STAFF_FIRST_EMAIL when it is missing. A new STAFF_FIRST_PASSWORD on
        the server gives that account the new password again: the way back in for an owner who forgot theirs."""
        email, password = settings.STAFF_FIRST_EMAIL.strip().lower(), settings.STAFF_FIRST_PASSWORD.get_secret_value().strip()
        if not email and not password:
            return
        if not re.match(EMAIL, email) or len(password) < MIN_PASSWORD:
            logger.error("The first account was not made: STAFF_FIRST_EMAIL must be an email, and STAFF_FIRST_PASSWORD at least %d letters.", MIN_PASSWORD)
            return
        person = await self._one(users.c.email == email)
        if person and await password_ok(password, person["seed_hash"]):
            return  # made from this very password before; the person has their own by now
        kept, now = await hash_password(password), utcnow()
        if person:
            await self._set_password(person["id"], kept, seed_hash=kept, role=OWNER, active=True)
            logger.warning("STAFF_FIRST_PASSWORD is new: %s is an owner again, with that password", email)
            return
        try:
            async with get_engine().begin() as conn:
                await conn.execute(users.insert().values(
                    email=email, name=email.split("@")[0], role=OWNER, active=True, password_hash=kept, must_change_password=True,
                    seed_hash=kept, created_by="the server", created_at=now, updated_at=now))
            logger.info("Made the first account: %s", email)
        except IntegrityError:
            pass  # another copy of the server made it at the same moment


staff_service = StaffService()
