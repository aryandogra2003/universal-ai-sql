import uuid

from pydantic import BaseModel, EmailStr, Field

from app.models import Role


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role  # the CURRENT user's role in this workspace


class MemberAdd(BaseModel):
    email: EmailStr
    role: Role


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: Role
