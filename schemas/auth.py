from pydantic import BaseModel, Field

from web.schemas._password import PasswordBytes


class LoginRequest(BaseModel):
    username: str           = Field(min_length=1, max_length=100)
    password: PasswordBytes = Field(min_length=1)


class ChangePasswordRequest(BaseModel):
    current_password: PasswordBytes = Field(min_length=1)
    new_password:     PasswordBytes = Field(min_length=6)
    confirm_password: PasswordBytes = Field(min_length=1)


class UserInfo(BaseModel):
    id: int
    username: str
    role: str
    display_name: str | None
    force_change_pw: bool
