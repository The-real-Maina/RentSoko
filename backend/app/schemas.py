from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import LeaseStatus, PaymentMethod, UnitStatus


class LoginInput(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OTPChallengeResponse(BaseModel):
    challenge_id: str
    expires_in_seconds: int


class OTPVerifyInput(BaseModel):
    challenge_id: str
    code: Annotated[str, Field(pattern=r"^\d{6}$")]


class UserRead(BaseModel):
    id: str
    email: EmailStr
    role: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: Annotated[str, Field(min_length=10, max_length=128)]


class PaymentStatusSummary(BaseModel):
    status: str
    count: int
    amount: Decimal


class PersonCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=160)]
    email: EmailStr
    phone: Annotated[str, Field(min_length=5, max_length=32)]
    password: Annotated[str, Field(min_length=10, max_length=128)]


class RegisterInput(PersonCreate):
    role: Literal["landlord", "agency", "tenant"]


class PropertyCreate(BaseModel):
    landlord_id: str
    name: Annotated[str, Field(min_length=1, max_length=160)]
    address: Annotated[str, Field(min_length=1, max_length=300)]
    county: Annotated[str, Field(min_length=1, max_length=100)] = "Nairobi"


class UnitCreate(BaseModel):
    property_id: str
    unit_number: Annotated[str, Field(min_length=1, max_length=60)]
    bedrooms: Annotated[int, Field(ge=0, le=100)] = 0
    rent_amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    status: UnitStatus = UnitStatus.VACANT


class AgreementCreate(BaseModel):
    unit_id: str
    agency_id: str
    commission_rate: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def valid_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("Agreement end date must be on or after its start date.")
        return self


class LeaseCreate(BaseModel):
    tenant_id: str
    unit_id: str
    start_date: date
    end_date: date | None = None
    monthly_rent: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]

    @model_validator(mode="after")
    def valid_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("Lease end date must be on or after its start date.")
        return self


class UpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LandlordUpdate(UpdateInput):
    name: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    phone: Annotated[str, Field(min_length=5, max_length=32)] | None = None


class AgencyUpdate(LandlordUpdate):
    pass


class TenantUpdate(LandlordUpdate):
    pass


class PropertyUpdate(UpdateInput):
    name: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    address: Annotated[str, Field(min_length=1, max_length=300)] | None = None
    county: Annotated[str, Field(min_length=1, max_length=100)] | None = None


class UnitUpdate(UpdateInput):
    unit_number: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    bedrooms: Annotated[int, Field(ge=0, le=100)] | None = None
    rent_amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)] | None = None
    status: UnitStatus | None = None


class AgreementUpdate(UpdateInput):
    commission_rate: Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)] | None = None
    start_date: date | None = None
    end_date: date | None = None


class LeaseUpdate(UpdateInput):
    monthly_rent: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)] | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: LeaseStatus | None = None


class PaymentCreate(BaseModel):
    lease_id: str
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    paid_at: datetime
    method: PaymentMethod
    reference: Annotated[str | None, Field(max_length=120)] = None

    @field_validator("paid_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Payment date and time must include a timezone.")
        return value


class DashboardResponse(BaseModel):
    properties: int
    units: int
    active_tenants: int
    rent_collected: Decimal
    currency: str = "KES"
    recent_payments: list[dict]
    payment_summary: list[PaymentStatusSummary]


class ErrorResponse(BaseModel):
    detail: str
