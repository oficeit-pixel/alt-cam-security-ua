import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Integer,
    String,
    Text,
    Numeric,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bot.db.base import Base


class SiteLead(Base):
    __tablename__ = "site_leads"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    type: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB)
    page: Mapped[str] = mapped_column(String(1000))
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", index=True)
    telegram_error: Mapped[str | None] = mapped_column(Text)
    telegram_delivered: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")


class UserRole(str, enum.Enum):
    client = "client"
    installer = "installer"
    admin = "admin"


class OrderStatus(str, enum.Enum):
    draft = "draft"
    published = "published"
    in_progress = "in_progress"
    completed = "completed"
    canceled = "canceled"


class BidStatus(str, enum.Enum):
    pending = "pending"
    accepted = "accepted"
    rejected = "rejected"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.client)
    full_name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(255))
    accepted_terms: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    installer_profile: Mapped[Optional["InstallerProfile"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    orders: Mapped[list["Order"]] = relationship(
        foreign_keys="Order.client_id", back_populates="client"
    )
    bids: Mapped[list["OrderBid"]] = relationship(back_populates="installer")


class InstallerProfile(Base):
    __tablename__ = "installer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    fop_code: Mapped[str | None] = mapped_column(String(64))
    test_score: Mapped[int | None] = mapped_column(Integer)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    portfolio_photos: Mapped[list[str]] = mapped_column(JSONB, default=list)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="installer_profile")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    category: Mapped[str] = mapped_column(String(32))
    object_type: Mapped[str] = mapped_column(String(128))
    points_count: Mapped[str] = mapped_column(String(64))
    require_ups: Mapped[bool] = mapped_column(Boolean, default=False)
    photos: Mapped[list[str]] = mapped_column(JSONB, default=list)
    estimated_price_min: Mapped[int | None] = mapped_column(Integer)
    estimated_price_max: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus), default=OrderStatus.draft
    )
    selected_installer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    client: Mapped["User"] = relationship(foreign_keys=[client_id], back_populates="orders")
    selected_installer: Mapped[Optional["User"]] = relationship(
        foreign_keys=[selected_installer_id]
    )
    bids: Mapped[list["OrderBid"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderBid(Base):
    __tablename__ = "order_bids"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    installer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    price_offer: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    status: Mapped[BidStatus] = mapped_column(Enum(BidStatus), default=BidStatus.pending)

    order: Mapped["Order"] = relationship(back_populates="bids")
    installer: Mapped["User"] = relationship(back_populates="bids")


class WebOrder(Base):
    __tablename__ = "web_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    customer: Mapped[dict] = mapped_column(JSONB, default=dict)
    delivery: Mapped[dict] = mapped_column(JSONB, default=dict)
    items: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    status: Mapped[str] = mapped_column(String(32), default="new", index=True)
    manager_note: Mapped[str | None] = mapped_column(Text)
    tracking_number: Mapped[str | None] = mapped_column(String(120), index=True)
    tracking_provider: Mapped[str | None] = mapped_column(String(32))
    telegram_username: Mapped[str | None] = mapped_column(String(64), index=True)
    drive_folder_url: Mapped[str | None] = mapped_column(String(500))
    supplier_order_number: Mapped[str | None] = mapped_column(String(120), index=True)
    problem_note: Mapped[str | None] = mapped_column(Text)
    assigned_admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), index=True)
    status_history: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event: Mapped[str] = mapped_column(String(64), index=True)
    session_id: Mapped[str | None] = mapped_column(String(128), index=True)
    page: Mapped[str | None] = mapped_column(String(255))
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class PriceOverride(Base):
    __tablename__ = "price_overrides"

    product_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    price_uah: Mapped[float] = mapped_column(Numeric(12, 2))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(24), default="admin")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminAuthToken(Base):
    __tablename__ = "admin_auth_tokens"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    admin_id: Mapped[int] = mapped_column(ForeignKey("admin_users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin_users.id", ondelete="SET NULL"), index=True)
    admin_email: Mapped[str] = mapped_column(String(180), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(96))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Inquiry(Base):
    """One client request moving through the order pipeline (site lead, site order or bot chat)."""

    __tablename__ = "inquiries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(String(24), index=True)
    status: Mapped[str] = mapped_column(String(32), default="new", server_default="new", index=True)
    client_tg_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    client_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    client_username: Mapped[str | None] = mapped_column(String(64))
    client_name: Mapped[str | None] = mapped_column(String(255))
    business_connection_id: Mapped[str | None] = mapped_column(String(64), index=True)
    phone: Mapped[str | None] = mapped_column(String(32), index=True)
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    site_lead_id: Mapped[int | None] = mapped_column(ForeignKey("site_leads.id", ondelete="SET NULL"), index=True)
    web_order_id: Mapped[int | None] = mapped_column(ForeignKey("web_orders.id", ondelete="SET NULL"), index=True)
    payment_method: Mapped[str | None] = mapped_column(String(16))
    ttn: Mapped[str | None] = mapped_column(String(32), index=True)
    np_status_code: Mapped[str | None] = mapped_column(String(8))
    supplier_order_number: Mapped[str | None] = mapped_column(String(120))
    closed_reason: Mapped[str | None] = mapped_column(Text)
    awaiting_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    reminder_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    taken_by: Mapped[int | None] = mapped_column(BigInteger)
    last_client_msg_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_owner_msg_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followup_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_history: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class InquiryEvent(Base):
    """Message/status log; owner_message_id maps owner-chat notifications back to inquiries."""

    __tablename__ = "inquiry_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    inquiry_id: Mapped[int] = mapped_column(ForeignKey("inquiries.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    actor: Mapped[str] = mapped_column(String(16))
    text: Mapped[str | None] = mapped_column(Text)
    owner_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    owner_message_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class PipelineContact(Base):
    """Owner / second contact chat ids auto-registered by /start (used when env ids are not set)."""

    __tablename__ = "pipeline_contacts"

    role: Mapped[str] = mapped_column(String(16), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    username: Mapped[str | None] = mapped_column(String(64))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BusinessConnectionRecord(Base):
    """Telegram Business connections of this bot; only the owner's connection is used."""

    __tablename__ = "business_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    user_chat_id: Mapped[int] = mapped_column(BigInteger)
    username: Mapped[str | None] = mapped_column(String(64))
    can_reply: Mapped[bool] = mapped_column(Boolean, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AIChatPref(Base):
    """Per-client switch for the AI consultant (owner /ai_off, automatic pause after hand-off or owner reply)."""

    __tablename__ = "ai_chat_prefs"

    client_tg_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class WebChatThread(Base):
    __tablename__ = "web_chat_threads"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    inquiry_id: Mapped[int | None] = mapped_column(ForeignKey("inquiries.id", ondelete="SET NULL"), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    telegram_code_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    telegram_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    whatsapp_phone: Mapped[str | None] = mapped_column(String(16))
    whatsapp_consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    whatsapp_reference: Mapped[str | None] = mapped_column(String(22), unique=True)
