from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import LeaseStatus, MaintenanceResponsibility, PaymentMethod, UnitStatus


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
    new_password: Annotated[str, Field(min_length=8, max_length=128)]


class PaymentStatusSummary(BaseModel):
    status: str
    count: int
    amount: Decimal


class PersonCreate(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=160)]
    email: EmailStr
    phone: Annotated[str, Field(min_length=5, max_length=32)]
    password: Annotated[str, Field(min_length=8, max_length=128)]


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


class AgreementRequestCreate(BaseModel):
    unit_id: str
    agency_id: str
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def valid_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("Agreement end date must be on or after its start date.")
        return self


class AgreementAgencyResponse(BaseModel):
    decision: Literal["accept", "decline"]
    commission_rate: Annotated[
        Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)
    ] | None = None

    @model_validator(mode="after")
    def accepted_agreement_requires_rate(self):
        if self.decision == "accept" and self.commission_rate is None:
            raise ValueError("A commission rate is required to accept an agreement.")
        return self


class AgreementLandlordResponse(BaseModel):
    decision: Literal["approve", "decline"]


class LeaseCreate(BaseModel):
    tenant_id: str
    unit_id: str
    start_date: date
    end_date: date | None = None
    monthly_rent: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    rent_due_day: Annotated[int, Field(ge=1, le=31)] = 1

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
    rent_due_day: Annotated[int, Field(ge=1, le=31)] | None = None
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


class TenantPaymentInitiate(BaseModel):
    lease_id: str
    amount: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    method: PaymentMethod
    reference: Annotated[str | None, Field(max_length=120)] = None
    payer_phone: Annotated[str | None, Field(min_length=9, max_length=16)] = None

    @field_validator("reference")
    @classmethod
    def clean_reference(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @model_validator(mode="after")
    def validate_payment_details(self):
        if self.method == PaymentMethod.MPESA and not self.payer_phone:
            raise ValueError("A phone number is required for M-Pesa payments.")
        if self.method == PaymentMethod.BANK_TRANSFER and not self.reference:
            raise ValueError("Enter the bank transaction reference.")
        return self


class TenantRequestCreate(BaseModel):
    lease_id: str
    request_type: Literal["maintenance", "renewal", "move_out"]
    subject: Annotated[str, Field(min_length=1, max_length=160)]
    description: Annotated[str, Field(min_length=1, max_length=4000)]

    @field_validator("subject", "description")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


class TenantRequestDecision(BaseModel):
    status: Literal["in_progress", "resolved", "accepted", "declined", "closed"]
    response: Annotated[str | None, Field(max_length=4000)] = None
    contractor_name: Annotated[str | None, Field(max_length=160)] = None
    contractor_phone: Annotated[str | None, Field(max_length=32)] = None
    scheduled_at: datetime | None = None
    actual_cost: Annotated[
        Decimal, Field(ge=0, max_digits=12, decimal_places=2)
    ] | None = None
    completion_notes: Annotated[str | None, Field(max_length=4000)] = None

    @field_validator("response", "contractor_name", "contractor_phone", "completion_notes")
    @classmethod
    def clean_response(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @field_validator("scheduled_at")
    @classmethod
    def require_schedule_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Scheduled visit must include a timezone.")
        return value

    @model_validator(mode="after")
    def require_decline_reason(self):
        if self.status == "declined" and not self.response:
            raise ValueError("Provide a reason when declining a request.")
        if self.status == "resolved" and (
            self.actual_cost is None or not self.completion_notes
        ):
            raise ValueError("Enter the final cost and completion notes before resolving the issue.")
        return self


class MaintenanceTriageInput(BaseModel):
    responsibility: MaintenanceResponsibility
    estimated_cost: Annotated[
        Decimal, Field(ge=0, max_digits=12, decimal_places=2)
    ] | None = None
    response: Annotated[str | None, Field(max_length=4000)] = None

    @field_validator("response")
    @classmethod
    def clean_response(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @model_validator(mode="after")
    def require_estimate_for_owner_approval(self):
        if (
            self.responsibility in {
                MaintenanceResponsibility.LANDLORD,
                MaintenanceResponsibility.SHARED,
            }
            and self.estimated_cost is None
        ):
            raise ValueError("Provide an estimated cost before requesting owner approval.")
        return self


class MaintenanceOwnerApprovalInput(BaseModel):
    decision: Literal["approve", "decline"]
    response: Annotated[str | None, Field(max_length=4000)] = None

    @field_validator("response")
    @classmethod
    def clean_response(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None

    @model_validator(mode="after")
    def require_decline_reason(self):
        if self.decision == "decline" and not self.response:
            raise ValueError("Provide a reason when declining the estimate.")
        return self


class TenantNoticeCreate(BaseModel):
    lease_id: str
    title: Annotated[str, Field(min_length=1, max_length=160)]
    body: Annotated[str, Field(min_length=1, max_length=4000)]

    @field_validator("title", "body")
    @classmethod
    def trim_notice_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


class InspectionCreate(BaseModel):
    lease_id: str
    inspection_type: Literal["move_in", "routine", "move_out"]
    inspection_date: date
    kitchen_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    bathroom_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    living_area_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    bedroom_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    plumbing_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    electrical_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    doors_windows_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    common_areas_condition: Literal["good", "needs_repair", "damaged", "not_inspected"] = "not_inspected"
    notes: Annotated[str | None, Field(max_length=4000)] = None

    @field_validator("notes")
    @classmethod
    def clean_inspection_notes(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None


class DashboardResponse(BaseModel):
    properties: int
    units: int
    active_tenants: int
    rent_collected: Decimal
    currency: str = "KES"
    recent_payments: list[dict]
    payment_summary: list[PaymentStatusSummary]
    tenant_rent_accounts: list[dict] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    detail: str
