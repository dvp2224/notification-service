import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class NotificationRequest(Base):
    """A single logical send request, which fans out into one Notification
    row per resolved channel. Idempotency is enforced at this level."""

    __tablename__ = "notification_requests"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_request_user_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    template_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="request", cascade="all, delete-orphan"
    )
