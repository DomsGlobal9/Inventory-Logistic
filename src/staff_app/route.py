"""Signing in to the Logistics admin page, and the people who may.

/auth/state, /auth/login   open (src/core/access_guard.py); everything else needs a sign-in.
/auth/people...            owners only. An API key is not a person, so it cannot use them.
"""
from typing import Any, Awaitable, Dict, List
from fastapi import APIRouter, Depends, HTTPException, Request, status
from src.config.security_config import security_config
from src.core.access_guard import client_ip, presented_key
from src.staff_app.schemas import (
    Done, NewPassword, NewPerson, Person, PersonChange, PersonWithPassword, SignedIn, SignIn, SignInState,
)
from src.staff_app.services import OWNER, StaffError, staff_service

router = APIRouter(prefix="/auth", tags=["Staff sign-in"])


async def call(work: Awaitable[Any]) -> Any:
    try:
        return await work
    except StaffError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc


async def signed_in(request: Request) -> Dict[str, Any]:
    person = getattr(request.state, "staff", None)
    if person is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    return person


async def owner(person: Dict[str, Any] = Depends(signed_in)) -> Dict[str, Any]:
    if person["role"] != OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can do this.")
    return person


@router.get("/state", response_model=SignInState, summary="Is a sign-in needed here?")
async def state():
    return {"sign_in_required": security_config.keys_required, "ready": await call(staff_service.any_account())}


@router.post("/login", response_model=SignedIn, summary="Sign in with email and password")
async def login(body: SignIn, request: Request):
    token, person, expires = await call(staff_service.sign_in(body.email, body.password, client_ip(request.scope)))
    return {"token": token, "expires_at": expires, "person": person}


@router.get("/me", response_model=Person, summary="Who is signed in")
async def me(person: Dict[str, Any] = Depends(signed_in)):
    return person


@router.post("/logout", response_model=Done, summary="Sign out of this browser")
async def logout(request: Request, _: Dict[str, Any] = Depends(signed_in)):
    await call(staff_service.sign_out(presented_key(request.scope)))
    return {"ok": True}


@router.post("/password", response_model=Person, summary="Change my password (signs me out everywhere else)")
async def change_password(body: NewPassword, request: Request, person: Dict[str, Any] = Depends(signed_in)):
    return await call(staff_service.change_password(person, presented_key(request.scope), body.current, body.new, client_ip(request.scope)))


@router.get("/people", response_model=List[Person], summary="Everyone with an account (owners)")
async def people(_: Dict[str, Any] = Depends(owner)):
    return await call(staff_service.people())


@router.post("/people", response_model=PersonWithPassword, status_code=status.HTTP_201_CREATED, summary="Add a person (owners)")
async def add_person(body: NewPerson, by: Dict[str, Any] = Depends(owner)):
    person, password = await call(staff_service.add(body.email, body.name, body.role, by))
    return {"person": person, "temporary_password": password}


@router.patch("/people/{person_id}", response_model=Person, summary="Change a name or role, or switch off / on (owners)")
async def change_person(person_id: int, body: PersonChange, by: Dict[str, Any] = Depends(owner)):
    return await call(staff_service.change(person_id, body.model_dump(exclude_none=True), by))


@router.post("/people/{person_id}/reset-password", response_model=PersonWithPassword, summary="Give a person a new temporary password (owners)")
async def reset_password(person_id: int, by: Dict[str, Any] = Depends(owner)):
    person, password = await call(staff_service.reset_password(person_id, by))
    return {"person": person, "temporary_password": password}
