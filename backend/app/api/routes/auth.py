"""/api/auth: register, login, current user."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.core.rate_limit import client_ip
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Role, User, Workspace, WorkspaceMember
from app.schemas.auth import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, db: AsyncSession = Depends(get_db)) -> User:
    user = User(
        email=body.email.lower(),
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
    )
    # Every new user gets a personal workspace they own, so the app is usable right away.
    workspace = Workspace(name=f"{user.full_name}'s workspace")
    workspace.members.append(WorkspaceMember(user=user, role=Role.owner))
    db.add_all([user, workspace])
    try:
        # One transaction: user + workspace + membership are saved together, or not at all.
        await db.commit()
    except IntegrityError:
        # The UNIQUE index on users.email fired. Checking with a SELECT first would
        # still race (two requests at once); letting the DB decide is the safe way.
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered") from None
    await db.refresh(user)  # load server-generated columns (created_at)
    return user


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)) -> TokenOut:
    # Per IP and per account: slows password guessing against one user or from one source.
    limiter = request.app.state.login_limiter
    limiter.check(f"ip:{client_ip(request)}")
    limiter.check(f"email:{body.email.lower()}")
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    # Same message (and same slow hash work, see security.py) whether the email or the
    # password is wrong, so attackers can't find out which emails are registered.
    password_ok = verify_password(body.password, user.password_hash if user else None)
    if user is None or not password_ok or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenOut(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> User:
    return user
