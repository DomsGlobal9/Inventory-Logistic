from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

Role = Literal["owner", "staff"]
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class SignInState(BaseModel):
    sign_in_required: bool = Field(..., description="False only on a development server without keys")
    ready: bool = Field(..., description="There is at least one account")


class Person(BaseModel):
    id: int
    email: str
    name: str
    role: Role
    active: bool
    must_change_password: bool
    created_by: Optional[str] = None
    created_at: datetime
    last_sign_in_at: Optional[datetime] = None


class SignIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


class SignedIn(BaseModel):
    token: str = Field(..., description="Send it as Authorization: Bearer <token>")
    expires_at: datetime
    person: Person


class NewPassword(BaseModel):
    current: str = Field(..., min_length=1, max_length=200)
    new: str = Field(..., min_length=12, max_length=200)


class NewPerson(BaseModel):
    email: str = Field(..., max_length=200, pattern=EMAIL)
    name: str = Field(..., min_length=1, max_length=100)
    role: Role = "staff"

    @field_validator("email", "name", mode="before")
    @classmethod
    def _trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class PersonChange(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    role: Optional[Role] = None
    active: Optional[bool] = None


class PersonWithPassword(BaseModel):
    person: Person
    temporary_password: str = Field(..., description="Shown once. They choose their own at the first sign-in")


class Done(BaseModel):
    ok: bool = True
