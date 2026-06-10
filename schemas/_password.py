"""Shared password length validator.

bcrypt silently truncates input past 72 bytes. Pydantic's ``max_length``
counts characters, not bytes — a 25-character Thai password (≈75 bytes)
sneaks past ``max_length=72`` but bcrypt then quietly drops the tail.

Use ``PasswordBytes`` for any field that flows into ``hash_password``
or ``verify_password`` so the API rejects over-long passwords at the
boundary with a clear 422 instead of silently weakening the hash.
"""

from typing import Annotated

from pydantic import AfterValidator

_PW_MAX_BYTES = 72


def _validate_password_bytes(v: str) -> str:
    if v and len(v.encode("utf-8")) > _PW_MAX_BYTES:
        raise ValueError(
            f"รหัสผ่านยาวเกินไป (รองรับสูงสุด {_PW_MAX_BYTES} bytes; "
            "ภาษาไทยประมาณ 24 ตัวอักษร)"
        )
    return v


PasswordBytes = Annotated[str, AfterValidator(_validate_password_bytes)]
