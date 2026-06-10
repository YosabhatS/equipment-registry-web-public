from typing import Literal

from pydantic import BaseModel, Field

from web.schemas._password import PasswordBytes


class UserCreate(BaseModel):
    username: str               = Field(min_length=1, max_length=100)
    password: PasswordBytes     = Field(min_length=6)
    role: str                   = "user"
    display_name: str | None    = Field(None, max_length=200)


class UserUpdate(BaseModel):
    role: Literal["admin", "user"] | None = None
    display_name: str | None    = Field(None, max_length=200)
    is_active: bool | None      = None


class UserResetPassword(BaseModel):
    current_password: PasswordBytes = Field(min_length=1)
    new_password:     PasswordBytes = Field(min_length=6)


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str | None
    role: str
    is_active: bool
    force_change_pw: bool

    model_config = {"from_attributes": True}
