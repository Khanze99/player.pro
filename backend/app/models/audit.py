import uuid
from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class AuditLog(Base):
    """Аудит изменений статусов доступности и травм (НФТ, раздел 11 ТЗ)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("num_nonnulls(actor_id, system_admin_id) = 1", name="ck_audit_exactly_one_actor"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    system_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("system_admins.id", name="fk_audit_logs_system_admin_id_system_admins"),
        index=True,
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(64))  # availability.set, injury.create, ...
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
