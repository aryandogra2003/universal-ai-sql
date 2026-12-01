from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class User(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "users"

    # unique=True creates a UNIQUE index: the DB itself refuses a second account with
    # the same email, even if two register requests race each other.
    # We always store emails lowercased (see routes/auth.py) so "A@x.com" == "a@x.com".
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")

    # relationship(): not a column. It lets Python code follow the foreign key
    # (user.memberships) instead of writing the join by hand.
    memberships: Mapped[list["WorkspaceMember"]] = relationship(  # noqa: F821
        back_populates="user", cascade="all, delete-orphan"
    )
