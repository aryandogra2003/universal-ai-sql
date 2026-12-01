"""
API schemas (Pydantic) vs models (SQLAlchemy) — two different jobs:

  models/  = how data is STORED (tables, columns, foreign keys)
  schemas/ = what goes OVER THE WIRE (request bodies, responses)

Keeping them separate is what stops `password_hash` from ever leaking into a
response: UserOut simply doesn't have that field. FastAPI validates every request
body against its schema (422 if wrong) and filters every response through
`response_model`, dropping any field the schema doesn't list.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr  # validates the format, e.g. rejects "bob@"
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    # from_attributes: allow building this from an ORM object (user.email, ...)
    # instead of only from a dict.
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    created_at: datetime
