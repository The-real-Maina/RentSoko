import enum
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, enum.Enum):
    ADMIN = "admin"
    LANDLORD = "landlord"
    AGENCY = "agency"
    TENANT = "tenant"


class UnitStatus(str, enum.Enum):
    VACANT = "vacant"
    OCCUPIED = "occupied"
    MAINTENANCE = "maintenance"


class LeaseStatus(str, enum.Enum):
    ACTIVE = "active"
    ENDED = "ended"


class PaymentMethod(str, enum.Enum):
    MPESA = "mpesa"
    BANK_TRANSFER = "bank_transfer"
    CASH = "cash"
    OTHER = "other"


class PaymentProvider(str, enum.Enum):
    MANUAL = "manual"
    DARAJA = "daraja"


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    REVERSED = "reversed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Enum(Role, native_enum=False), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    landlord: Mapped["Landlord | None"] = relationship(back_populates="user", uselist=False)
    agency: Mapped["Agency | None"] = relationship(back_populates="user", uselist=False)
    tenant: Mapped["Tenant | None"] = relationship(back_populates="user", uselist=False)


class OTPChallenge(Base):
    __tablename__ = "otp_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Landlord(Base):
    __tablename__ = "landlords"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    user: Mapped[User] = relationship(back_populates="landlord")
    properties: Mapped[list["Property"]] = relationship(back_populates="landlord")


class Agency(Base):
    __tablename__ = "agencies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    user: Mapped[User] = relationship(back_populates="agency")
    agreements: Mapped[list["ManagementAgreement"]] = relationship(back_populates="agency")


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    user: Mapped[User] = relationship(back_populates="tenant")
    leases: Mapped[list["Lease"]] = relationship(back_populates="tenant")


class Property(Base):
    __tablename__ = "properties"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    landlord_id: Mapped[str] = mapped_column(ForeignKey("landlords.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str] = mapped_column(String(300))
    county: Mapped[str] = mapped_column(String(100), default="Nairobi")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    landlord: Mapped[Landlord] = relationship(back_populates="properties")
    units: Mapped[list["Unit"]] = relationship(back_populates="property")


class Unit(Base):
    __tablename__ = "units"
    __table_args__ = (UniqueConstraint("property_id", "unit_number", name="uq_unit_number_per_property"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    property_id: Mapped[str] = mapped_column(ForeignKey("properties.id"), index=True)
    unit_number: Mapped[str] = mapped_column(String(60))
    bedrooms: Mapped[int] = mapped_column(default=0)
    rent_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[UnitStatus] = mapped_column(Enum(UnitStatus, native_enum=False), default=UnitStatus.VACANT)
    property: Mapped[Property] = relationship(back_populates="units")
    agreements: Mapped[list["ManagementAgreement"]] = relationship(back_populates="unit")
    leases: Mapped[list["Lease"]] = relationship(back_populates="unit")


class ManagementAgreement(Base):
    __tablename__ = "management_agreements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    unit_id: Mapped[str] = mapped_column(ForeignKey("units.id"), index=True)
    agency_id: Mapped[str] = mapped_column(ForeignKey("agencies.id"), index=True)
    commission_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    unit: Mapped[Unit] = relationship(back_populates="agreements")
    agency: Mapped[Agency] = relationship(back_populates="agreements")


class Lease(Base):
    __tablename__ = "leases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    unit_id: Mapped[str] = mapped_column(ForeignKey("units.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    monthly_rent: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[LeaseStatus] = mapped_column(Enum(LeaseStatus, native_enum=False), default=LeaseStatus.ACTIVE)
    tenant: Mapped[Tenant] = relationship(back_populates="leases")
    unit: Mapped[Unit] = relationship(back_populates="leases")
    payments: Mapped[list["Payment"]] = relationship(back_populates="lease")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    lease_id: Mapped[str] = mapped_column(ForeignKey("leases.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    commission_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    commission_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    landlord_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False))
    provider: Mapped[PaymentProvider] = mapped_column(Enum(PaymentProvider, native_enum=False), default=PaymentProvider.MANUAL)
    status: Mapped[PaymentStatus] = mapped_column(Enum(PaymentStatus, native_enum=False), default=PaymentStatus.COMPLETED, index=True)
    reference: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    checkout_request_id: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    merchant_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    payer_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    callback_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    remitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    lease: Mapped[Lease] = relationship(back_populates="payments")
