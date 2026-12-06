from contextlib import asynccontextmanager
import base64
import calendar
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import hmac
import json
import logging
import secrets
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine, get_db
from app.email_delivery import ensure_email_delivery_configured, send_email_otp
from app.models import (
    Agency,
    AgreementStatus,
    ActivityLog,
    Inspection,
    Landlord,
    Lease,
    LeaseStatus,
    MaintenanceResponsibility,
    ManagementAgreement,
    Notification,
    OTPChallenge,
    OwnerApprovalStatus,
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
    Property,
    Role,
    Tenant,
    TenantNotice,
    TenantRequest,
    TenantRequestStatus,
    TenantRequestType,
    Unit,
    UnitStatus,
    User,
)
from app.schemas import (
    AgreementAgencyResponse,
    AgreementCreate,
    AgreementLandlordResponse,
    AgreementRequestCreate,
    DashboardResponse,
    LeaseCreate,
    LoginInput,
    OTPChallengeResponse,
    OTPVerifyInput,
    PasswordChange,
    PaymentCreate,
    PersonCreate,
    PropertyCreate,
    RegisterInput,
    TokenResponse,
    TenantPaymentInitiate,
    UnitCreate,
    AgencyUpdate,
    AgreementUpdate,
    LandlordUpdate,
    LeaseUpdate,
    InspectionCreate,
    MaintenanceOwnerApprovalInput,
    MaintenanceTriageInput,
    PropertyUpdate,
    TenantUpdate,
    TenantNoticeCreate,
    TenantRequestCreate,
    TenantRequestDecision,
    UnitUpdate,
    UserRead,
)
from app.security import (
    CurrentUser,
    create_access_token,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.admin_email and settings.admin_password:
        with Session(engine) as db:
            admin_email = settings.admin_email.lower()
            existing = db.scalar(select(User).where(User.email == admin_email))
            if not existing:
                db.add(
                    User(
                        email=admin_email,
                        password_hash=hash_password(settings.admin_password),
                        role=Role.ADMIN,
                    )
                )
                db.commit()
    yield


app = FastAPI(
    title="RentSoko API",
    description="REST API for Kenyan rental, agency commission, and rent collection management.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
    allow_private_network=True,
)


def bad_request(message: str, code: int = 400) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def daraja_configuration() -> tuple[str, str, str, str, str]:
    consumer_key = settings.daraja_consumer_key
    consumer_secret = settings.daraja_consumer_secret
    shortcode = settings.daraja_shortcode
    passkey = settings.daraja_passkey
    callback_url = settings.daraja_callback_url
    if not consumer_key or not consumer_secret or not shortcode or not passkey or not callback_url:
        raise bad_request(
            "M-Pesa checkout is not configured. Set the Daraja sandbox credentials and public HTTPS callback URL.",
            503,
        )
    if not callback_url.startswith("https://"):
        raise bad_request("The Daraja callback URL must be publicly reachable over HTTPS.", 503)
    return consumer_key, consumer_secret, shortcode, passkey, callback_url


def daraja_json_request(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers=headers or {},
        method=method,
    )
    try:
        with urlopen(request, timeout=20) as response:
            response_body = response.read()
    except HTTPError as error:
        raise bad_request("M-Pesa could not process the request. Check the Daraja configuration.", 502) from error
    except (TimeoutError, URLError) as error:
        raise bad_request("Could not reach the M-Pesa service. Please try again.", 502) from error
    try:
        result = json.loads(response_body)
    except json.JSONDecodeError as error:
        raise bad_request("M-Pesa returned an invalid response.", 502) from error
    if not isinstance(result, dict):
        raise bad_request("M-Pesa returned an invalid response.", 502)
    return result


def daraja_access_token(consumer_key: str, consumer_secret: str) -> str:
    credentials = base64.b64encode(f"{consumer_key}:{consumer_secret}".encode("utf-8")).decode("ascii")
    host = "https://sandbox.safaricom.co.ke" if settings.daraja_environment == "sandbox" else "https://api.safaricom.co.ke"
    response = daraja_json_request(
        f"{host}/oauth/v1/generate?{urlencode({'grant_type': 'client_credentials'})}",
        headers={"Authorization": f"Basic {credentials}", "Accept": "application/json"},
    )
    token = response.get("access_token")
    if not isinstance(token, str) or not token:
        raise bad_request("M-Pesa authentication failed. Check the Daraja credentials.", 502)
    return token


def normalize_ke_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        digits = f"254{digits[1:]}"
    elif len(digits) == 9 and digits.startswith(("7", "1")):
        digits = f"254{digits}"
    if len(digits) != 12 or not digits.startswith("254") or digits[3] not in {"1", "7"}:
        raise bad_request("Enter a valid Kenyan M-Pesa phone number.")
    return digits


def daraja_stk_push(phone: str, amount: Decimal, unit_number: str) -> dict[str, str]:
    if amount != amount.to_integral_value():
        raise bad_request("M-Pesa payments must be entered as a whole number of Kenya shillings.")
    consumer_key, consumer_secret, shortcode, passkey, callback_url = daraja_configuration()
    token = daraja_access_token(consumer_key, consumer_secret)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode("utf-8")).decode("ascii")
    host = "https://sandbox.safaricom.co.ke" if settings.daraja_environment == "sandbox" else "https://api.safaricom.co.ke"
    response = daraja_json_request(
        f"{host}/mpesa/stkpush/v1/processrequest",
        method="POST",
        body={
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": int(amount),
            "PartyA": phone,
            "PartyB": shortcode,
            "PhoneNumber": phone,
            "CallBackURL": callback_url,
            "AccountReference": f"RentSoko-{unit_number}"[:12],
            "TransactionDesc": "Rent payment",
        },
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    if str(response.get("ResponseCode")) != "0":
        raise bad_request("M-Pesa did not accept the checkout request. Please try again.", 502)
    checkout_request_id = response.get("CheckoutRequestID")
    merchant_request_id = response.get("MerchantRequestID")
    if not isinstance(checkout_request_id, str) or not isinstance(merchant_request_id, str):
        raise bad_request("M-Pesa returned an incomplete checkout response.", 502)
    return {
        "checkout_request_id": checkout_request_id,
        "merchant_request_id": merchant_request_id,
    }


def daraja_stk_query(checkout_request_id: str) -> dict[str, Any]:
    consumer_key, consumer_secret, shortcode, passkey, _callback_url = daraja_configuration()
    token = daraja_access_token(consumer_key, consumer_secret)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode("utf-8")).decode("ascii")
    host = "https://sandbox.safaricom.co.ke" if settings.daraja_environment == "sandbox" else "https://api.safaricom.co.ke"
    return daraja_json_request(
        f"{host}/mpesa/stkpushquery/v1/query",
        method="POST",
        body={
            "BusinessShortCode": shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "CheckoutRequestID": checkout_request_id,
        },
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )


def profile_email(user: User) -> str:
    return user.email


def serialize_resource(
    db: Session,
    resource: str,
    record: Any,
    viewer_role: Role | None = None,
) -> dict[str, Any]:
    if resource in {"landlords", "agencies", "tenants"}:
        profile = record
        return {
            "id": profile.id,
            "name": profile.name,
            "email": profile_email(profile.user),
            "phone": profile.phone,
            "created_at": profile.created_at,
        }
    if resource == "properties":
        return {
            "id": record.id,
            "landlord_id": record.landlord_id,
            "landlord_name": record.landlord.name,
            "name": record.name,
            "address": record.address,
            "county": record.county,
            "created_at": record.created_at,
        }
    if resource == "units":
        today = date.today()
        agreement = db.scalar(
            select(ManagementAgreement)
            .where(
                ManagementAgreement.unit_id == record.id,
                ManagementAgreement.status == AgreementStatus.ACTIVE,
                ManagementAgreement.start_date <= today,
                or_(ManagementAgreement.end_date.is_(None), ManagementAgreement.end_date >= today),
            )
            .order_by(ManagementAgreement.start_date.desc(), ManagementAgreement.id.desc())
            .limit(1)
        )
        lease = db.scalar(
            select(Lease).where(
                Lease.unit_id == record.id, Lease.status == LeaseStatus.ACTIVE
            ).order_by(Lease.start_date.desc()).limit(1)
        )
        return {
            "id": record.id,
            "property_id": record.property_id,
            "property_name": record.property.name,
            "landlord_id": record.property.landlord_id,
            "landlord_name": record.property.landlord.name,
            "unit_number": record.unit_number,
            "bedrooms": record.bedrooms,
            "rent_amount": record.rent_amount,
            "status": record.status.value,
            "agency_id": agreement.agency_id if agreement else None,
            "agency_name": agreement.agency.name if agreement else None,
            "tenant_name": lease.tenant.name if lease else None,
        }
    if resource == "agreements":
        return {
            "id": record.id,
            "unit_id": record.unit_id,
            "unit_number": record.unit.unit_number,
            "property_name": record.unit.property.name,
            "landlord_name": record.unit.property.landlord.name,
            "agency_id": record.agency_id,
            "agency_name": record.agency.name,
            "commission_rate": record.commission_rate,
            "status": record.status.value,
            "start_date": record.start_date,
            "end_date": record.end_date,
        }
    if resource == "leases":
        return {
            "id": record.id,
            "tenant_id": record.tenant_id,
            "tenant_name": record.tenant.name,
            "unit_id": record.unit_id,
            "unit_number": record.unit.unit_number,
            "property_name": record.unit.property.name,
            "landlord_name": record.unit.property.landlord.name,
            "start_date": record.start_date,
            "end_date": record.end_date,
            "monthly_rent": record.monthly_rent,
            "rent_due_day": record.rent_due_day,
            "status": record.status.value,
        }
    if resource == "tenant-requests":
        lease = record.lease
        assigned_manager = (
            record.assigned_agency.name
            if record.assigned_agency_id
            else record.assigned_landlord.name
            if record.assigned_landlord_id
            else None
        )
        return {
            "id": record.id,
            "lease_id": record.lease_id,
            "tenant_name": record.tenant.name,
            "property_name": lease.unit.property.name,
            "unit_number": lease.unit.unit_number,
            "request_type": record.request_type.value,
            "subject": record.subject,
            "description": record.description,
            "status": record.status.value,
            "assigned_manager": assigned_manager,
            "can_triage": bool(
                (viewer_role == Role.AGENCY and record.assigned_agency_id)
                or (viewer_role == Role.LANDLORD and record.assigned_landlord_id)
            ),
            "response": record.response,
            "maintenance_responsibility": (
                record.maintenance_responsibility.value
                if record.maintenance_responsibility
                else None
            ),
            "estimated_cost": record.estimated_cost,
            "owner_approval_status": record.owner_approval_status.value,
            "contractor_name": record.contractor_name,
            "contractor_phone": record.contractor_phone,
            "scheduled_at": record.scheduled_at,
            "actual_cost": record.actual_cost,
            "completion_notes": record.completion_notes,
            "resolved_at": record.resolved_at,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }
    if resource == "tenant-notices":
        lease = record.lease
        return {
            "id": record.id,
            "lease_id": record.lease_id,
            "tenant_name": lease.tenant.name,
            "property_name": lease.unit.property.name,
            "unit_number": lease.unit.unit_number,
            "title": record.title,
            "body": record.body,
            "created_at": record.created_at,
        }
    if resource == "inspections":
        lease = record.lease
        return {
            "id": record.id,
            "lease_id": record.lease_id,
            "tenant_name": lease.tenant.name,
            "property_name": lease.unit.property.name,
            "unit_number": lease.unit.unit_number,
            "inspection_type": record.inspection_type,
            "inspection_date": record.inspection_date,
            "kitchen_condition": record.kitchen_condition,
            "bathroom_condition": record.bathroom_condition,
            "living_area_condition": record.living_area_condition,
            "bedroom_condition": record.bedroom_condition,
            "plumbing_condition": record.plumbing_condition,
            "electrical_condition": record.electrical_condition,
            "doors_windows_condition": record.doors_windows_condition,
            "common_areas_condition": record.common_areas_condition,
            "notes": record.notes,
            "created_by": record.created_by.email,
            "created_at": record.created_at,
        }
    if resource == "activity-logs":
        return {
            "id": record.id,
            "actor_email": record.actor_email,
            "actor_role": record.actor_role,
            "action": record.action,
            "resource_type": record.resource_type,
            "resource_id": record.resource_id,
            "summary": record.summary,
            "created_at": record.created_at,
        }
    if resource == "payments":
        lease = record.lease
        agreement = agreement_for_payment(db, lease.unit_id, record.paid_at.date())
        payment_data = {
            "id": record.id,
            "lease_id": record.lease_id,
            "tenant_name": lease.tenant.name,
            "unit_number": lease.unit.unit_number,
            "property_name": lease.unit.property.name,
            "landlord_name": lease.unit.property.landlord.name,
            "agency_name": agreement.agency.name if agreement else "Direct",
            "amount": record.amount,
            "commission_rate": record.commission_rate,
            "commission_amount": record.commission_amount,
            "landlord_amount": record.landlord_amount,
            "paid_at": record.paid_at,
            "method": record.method.value,
            "provider": record.provider.value,
            "status": record.status.value,
            "reference": record.reference,
            "remitted_at": record.remitted_at,
        }
        if viewer_role == Role.TENANT:
            payment_data.pop("commission_rate")
            payment_data.pop("commission_amount")
            payment_data.pop("landlord_amount")
        return payment_data
    raise bad_request("Unsupported resource.", 404)


def create_notification(
    db: Session,
    user_id: str,
    title: str,
    message: str,
    resource_type: str,
    resource_id: str,
    dedupe_key: str | None = None,
) -> None:
    if dedupe_key and db.scalar(
        select(Notification.id).where(Notification.dedupe_key == dedupe_key)
    ):
        return
    db.add(
        Notification(
            user_id=user_id,
            title=title,
            message=message,
            resource_type=resource_type,
            resource_id=resource_id,
            dedupe_key=dedupe_key,
        )
    )


def record_activity(
    db: Session,
    user: User | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    summary: str,
) -> None:
    db.add(
        ActivityLog(
            actor_email=user.email if user else "system",
            actor_role=user.role.value if user else "system",
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            summary=summary,
        )
    )


def rent_account_summary(db: Session, lease: Lease, today: date) -> dict[str, Any]:
    rent = lease.monthly_rent
    charge_dates: list[date] = []
    year, month = lease.start_date.year, lease.start_date.month
    while (year, month) <= (today.year, today.month):
        day = min(lease.rent_due_day, calendar.monthrange(year, month)[1])
        due_date = date(year, month, day)
        if (year, month) == (lease.start_date.year, lease.start_date.month):
            due_date = max(due_date, lease.start_date)
        if (
            due_date <= today
            and (lease.end_date is None or due_date <= lease.end_date)
        ):
            charge_dates.append(due_date)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1

    completed_payments = db.scalars(
        select(Payment).where(
            Payment.lease_id == lease.id,
            Payment.status == PaymentStatus.COMPLETED,
        )
    ).all()
    paid_to_date = sum(
        (
            payment.amount
            for payment in completed_payments
            if lease.start_date <= payment.paid_at.date() <= today
            and (lease.end_date is None or payment.paid_at.date() <= lease.end_date)
        ),
        Decimal("0.00"),
    )
    total_due = rent * len(charge_dates)
    remaining = paid_to_date
    first_unpaid_due_date = None
    for charge_date in charge_dates:
        if remaining >= rent:
            remaining -= rent
        else:
            first_unpaid_due_date = charge_date
            break
    balance = max(total_due - paid_to_date, Decimal("0.00"))
    credit = max(paid_to_date - total_due, Decimal("0.00"))

    upcoming_due_date = None
    if lease.status == LeaseStatus.ACTIVE and (
        lease.end_date is None or lease.end_date >= today
    ):
        next_year, next_month = today.year, today.month
        due_day = min(lease.rent_due_day, calendar.monthrange(next_year, next_month)[1])
        this_month_due = date(next_year, next_month, due_day)
        if this_month_due < lease.start_date:
            this_month_due = lease.start_date
        if this_month_due > today:
            upcoming_due_date = this_month_due
        else:
            if next_month == 12:
                next_year, next_month = next_year + 1, 1
            else:
                next_month += 1
            due_day = min(lease.rent_due_day, calendar.monthrange(next_year, next_month)[1])
            upcoming_due_date = date(next_year, next_month, due_day)
        if lease.end_date and upcoming_due_date > lease.end_date:
            upcoming_due_date = None

    due_date = first_unpaid_due_date if balance > 0 else upcoming_due_date
    status_text = (
        "overdue"
        if balance > 0 and due_date and due_date < today
        else "due"
        if balance > 0 and due_date and due_date <= today
        else "upcoming"
        if balance > 0
        else "credit"
        if credit > 0
        else "paid"
    )
    return {
        "lease_id": lease.id,
        "property_name": lease.unit.property.name,
        "unit_number": lease.unit.unit_number,
        "monthly_rent": rent,
        "rent_due_day": lease.rent_due_day,
        "rent_due_date": due_date,
        "charges_to_date": total_due,
        "paid_to_date": paid_to_date,
        "balance": balance,
        "credit": credit,
        "status": status_text,
    }


def generate_rental_reminders(db: Session, today: date) -> None:
    leases = db.scalars(
        select(Lease).where(
            Lease.status == LeaseStatus.ACTIVE,
            Lease.start_date <= today,
            or_(Lease.end_date.is_(None), Lease.end_date >= today),
        )
    ).all()
    for lease in leases:
        property_record = lease.unit.property
        agreement = agreement_for_payment(db, lease.unit_id, today)
        manager_user = (
            agreement.agency.user
            if agreement
            else property_record.landlord.user
        )
        summary = rent_account_summary(db, lease, today)
        due_date = summary["rent_due_date"]
        event = None
        if summary["balance"] > 0 and due_date:
            if due_date < today:
                event = "overdue"
            elif due_date == today:
                event = "due_today"
        elif due_date and (due_date - today).days == 3:
            event = "due_soon"

        if event:
            title, message = {
                "due_soon": (
                    "Rent due in 3 days",
                    f"Your KES {lease.monthly_rent} rent is due on {due_date.isoformat()}.",
                ),
                "due_today": (
                    "Rent due today",
                    f"Your KES {summary['balance']} rent balance is due today.",
                ),
                "overdue": (
                    "Rent is overdue",
                    f"Your rent balance of KES {summary['balance']} is overdue since {due_date.isoformat()}.",
                ),
            }[event]
            recipients = {
                lease.tenant.user_id,
                manager_user.id,
                property_record.landlord.user_id,
            }
            for recipient_id in recipients:
                create_notification(
                    db,
                    recipient_id,
                    title,
                    message if recipient_id == lease.tenant.user_id else (
                        f"{lease.tenant.name}, {property_record.name} / {lease.unit.unit_number}: {message}"
                    ),
                    "payments",
                    lease.id,
                    f"rent:{lease.id}:{due_date.isoformat()}:{event}:{recipient_id}",
                )

        if lease.end_date and (lease.end_date - today).days == 30:
            recipients = {
                lease.tenant.user_id,
                manager_user.id,
                property_record.landlord.user_id,
            }
            for recipient_id in recipients:
                create_notification(
                    db,
                    recipient_id,
                    "Lease expires in 30 days",
                    f"The lease for {property_record.name} / {lease.unit.unit_number} ends on {lease.end_date.isoformat()}.",
                    "leases",
                    lease.id,
                    f"lease-expiry:{lease.id}:{recipient_id}",
                )


def agreement_for_payment(db: Session, unit_id: str, paid_on: date) -> ManagementAgreement | None:
    return db.scalar(
        select(ManagementAgreement)
        .where(
            ManagementAgreement.unit_id == unit_id,
            ManagementAgreement.status == AgreementStatus.ACTIVE,
            ManagementAgreement.start_date <= paid_on,
            or_(ManagementAgreement.end_date.is_(None), ManagementAgreement.end_date >= paid_on),
        )
        .order_by(ManagementAgreement.start_date.desc(), ManagementAgreement.id.desc())
        .limit(1)
    )


def has_overlapping_agreement(
    db: Session,
    unit_id: str,
    start_date: date,
    end_date: date | None,
    exclude_id: str | None = None,
) -> bool:
    statement = select(ManagementAgreement.id).where(
        ManagementAgreement.unit_id == unit_id,
        ManagementAgreement.status != AgreementStatus.DECLINED,
        ManagementAgreement.start_date <= (end_date or date.max),
        or_(
            ManagementAgreement.end_date.is_(None),
            ManagementAgreement.end_date >= start_date,
        ),
    )
    if exclude_id:
        statement = statement.where(ManagementAgreement.id != exclude_id)
    return db.scalar(statement.limit(1)) is not None


def otp_code_hash(challenge_id: str, code: str) -> str:
    value = f"{challenge_id}:{code}".encode()
    return hmac.new(settings.jwt_secret.encode(), value, hashlib.sha256).hexdigest()


def console_otp_enabled() -> bool:
    return settings.app_env == "development" and settings.otp_log_to_console


def ensure_otp_delivery_configured() -> None:
    if not console_otp_enabled():
        ensure_email_delivery_configured()


def deliver_otp(email: str, code: str) -> None:
    if console_otp_enabled():
        logger.warning("Development OTP for %s: %s", email, code)
    else:
        send_email_otp(email, code)


def issue_otp_challenge(db: Session, user: User) -> dict[str, Any]:
    ensure_otp_delivery_configured()
    now = datetime.now(timezone.utc)
    db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    recent_challenge = db.scalar(
        select(OTPChallenge.id)
        .where(
            OTPChallenge.user_id == user.id,
            OTPChallenge.created_at > now - timedelta(seconds=settings.otp_cooldown_seconds),
        )
        .limit(1)
    )
    if recent_challenge:
        raise bad_request(
            f"Wait {settings.otp_cooldown_seconds} seconds before requesting another code.",
            429,
        )

    db.execute(delete(OTPChallenge).where(OTPChallenge.expires_at < now))
    for existing in db.scalars(
        select(OTPChallenge)
        .where(OTPChallenge.user_id == user.id, OTPChallenge.consumed_at.is_(None))
        .with_for_update()
    ):
        existing.consumed_at = now

    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = OTPChallenge(
        user_id=user.id,
        code_hash="",
        expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
    )
    db.add(challenge)
    db.flush()
    challenge.code_hash = otp_code_hash(challenge.id, code)
    deliver_otp(user.email, code)
    db.commit()
    return {
        "challenge_id": challenge.id,
        "expires_in_seconds": settings.otp_expire_minutes * 60,
    }


def visible_records(db: Session, resource: str, user: User):
    queries = {
        "landlords": select(Landlord),
        "agencies": select(Agency),
        "tenants": select(Tenant),
        "properties": select(Property),
        "units": select(Unit),
        "agreements": select(ManagementAgreement),
        "leases": select(Lease),
        "payments": select(Payment),
        "tenant-requests": select(TenantRequest),
        "tenant-notices": select(TenantNotice),
        "inspections": select(Inspection),
        "activity-logs": select(ActivityLog),
    }
    if resource not in queries:
        raise bad_request("Unknown resource.", 404)
    if resource == "activity-logs" and user.role != Role.ADMIN:
        raise bad_request("Only system administrators can access activity logs.", 403)
    statement = queries[resource]
    if user.role == Role.ADMIN:
        if resource == "payments":
            raise bad_request("Individual payment records are not available to system administrators.", 403)
        if resource == "activity-logs":
            return db.scalars(
                statement.order_by(ActivityLog.created_at.desc()).limit(500)
            ).all()
        return db.scalars(statement.order_by(statement.column_descriptions[0]["entity"].id)).all()

    if user.role == Role.LANDLORD:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        if not landlord:
            return []
        if resource == "landlords":
            statement = statement.where(Landlord.id == landlord.id)
        elif resource == "agencies":
            pass
        elif resource == "properties":
            statement = statement.where(Property.landlord_id == landlord.id)
        elif resource == "units":
            statement = statement.join(Property).where(Property.landlord_id == landlord.id)
        elif resource == "agreements":
            statement = statement.join(Unit).join(Property).where(Property.landlord_id == landlord.id)
        elif resource == "leases":
            statement = statement.join(Unit).join(Property).where(Property.landlord_id == landlord.id)
        elif resource == "payments":
            statement = statement.join(Lease).join(Unit).join(Property).where(Property.landlord_id == landlord.id)
        elif resource == "tenant-requests":
            statement = (
                statement.join(Lease)
                .join(Unit)
                .join(Property)
                .where(
                    or_(
                        TenantRequest.assigned_landlord_id == landlord.id,
                        Property.landlord_id == landlord.id,
                    )
                )
            )
        elif resource == "tenant-notices":
            statement = statement.where(TenantNotice.created_by_id == user.id)
        elif resource == "inspections":
            statement = (
                statement.join(Lease)
                .join(Unit)
                .join(Property)
                .where(Property.landlord_id == landlord.id)
            )
        else:
            return []
    elif user.role == Role.AGENCY:
        agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
        if not agency:
            return []
        if resource == "agencies":
            statement = statement.where(Agency.id == agency.id)
        elif resource == "agreements":
            statement = statement.where(ManagementAgreement.agency_id == agency.id)
        elif resource == "tenants":
            statement = statement.where(
                ~exists(
                    select(Lease.id).where(
                        Lease.tenant_id == Tenant.id,
                        Lease.status == LeaseStatus.ACTIVE,
                    )
                )
            )
        elif resource == "units":
            today = date.today()
            statement = statement.where(
                exists(
                    select(ManagementAgreement.id).where(
                        ManagementAgreement.unit_id == Unit.id,
                        ManagementAgreement.agency_id == agency.id,
                        ManagementAgreement.status == AgreementStatus.ACTIVE,
                        ManagementAgreement.start_date <= today,
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= today,
                        ),
                    )
                )
            )
        elif resource == "properties":
            today = date.today()
            statement = statement.where(
                exists(
                    select(ManagementAgreement.id)
                    .join(Unit, ManagementAgreement.unit_id == Unit.id)
                    .where(
                        Unit.property_id == Property.id,
                        ManagementAgreement.agency_id == agency.id,
                        ManagementAgreement.status == AgreementStatus.ACTIVE,
                        ManagementAgreement.start_date <= today,
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= today,
                        ),
                    )
                )
            )
        elif resource == "leases":
            today = date.today()
            statement = statement.where(
                exists(
                    select(ManagementAgreement.id).where(
                        ManagementAgreement.unit_id == Lease.unit_id,
                        ManagementAgreement.agency_id == agency.id,
                        ManagementAgreement.status == AgreementStatus.ACTIVE,
                        ManagementAgreement.start_date <= today,
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= today,
                        ),
                    )
                )
            )
        elif resource == "payments":
            statement = statement.join(Lease).where(
                exists(
                    select(ManagementAgreement.id).where(
                        ManagementAgreement.unit_id == Lease.unit_id,
                        ManagementAgreement.agency_id == agency.id,
                        ManagementAgreement.status == AgreementStatus.ACTIVE,
                        ManagementAgreement.start_date <= func.date(Payment.paid_at),
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= func.date(Payment.paid_at),
                        ),
                    )
                )
            )
        elif resource == "tenant-requests":
            statement = statement.where(TenantRequest.assigned_agency_id == agency.id)
        elif resource == "tenant-notices":
            statement = statement.where(TenantNotice.created_by_id == user.id)
        elif resource == "inspections":
            statement = statement.join(Lease).where(
                exists(
                    select(ManagementAgreement.id).where(
                        ManagementAgreement.unit_id == Lease.unit_id,
                        ManagementAgreement.agency_id == agency.id,
                        ManagementAgreement.status == AgreementStatus.ACTIVE,
                        ManagementAgreement.start_date <= Inspection.inspection_date,
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= Inspection.inspection_date,
                        ),
                    )
                )
            )
        else:
            return []
    elif user.role == Role.TENANT:
        tenant = db.scalar(select(Tenant).where(Tenant.user_id == user.id))
        if not tenant:
            return []
        if resource == "tenants":
            statement = statement.where(Tenant.id == tenant.id)
        elif resource == "leases":
            statement = statement.where(Lease.tenant_id == tenant.id)
        elif resource == "units":
            statement = statement.where(Unit.id.in_(select(Lease.unit_id).where(Lease.tenant_id == tenant.id)))
        elif resource == "properties":
            statement = statement.join(Unit).join(Lease).where(Lease.tenant_id == tenant.id)
        elif resource == "payments":
            statement = statement.join(Lease).where(Lease.tenant_id == tenant.id)
        elif resource == "tenant-requests":
            statement = statement.where(TenantRequest.tenant_id == tenant.id)
        elif resource == "tenant-notices":
            statement = statement.where(
                TenantNotice.lease_id.in_(
                    select(Lease.id).where(Lease.tenant_id == tenant.id)
                )
            )
        elif resource == "inspections":
            statement = statement.join(Lease).where(Lease.tenant_id == tenant.id)
        else:
            return []
    else:
        raise bad_request("This account role has no directory access.", 403)
    entity = statement.column_descriptions[0]["entity"]
    return db.scalars(statement.order_by(entity.id)).unique().all()


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/auth/login", response_model=TokenResponse | OTPChallengeResponse)
def login(payload: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise bad_request("Email or password is incorrect.", 401)
    if user.role == Role.ADMIN:
        return {"access_token": create_access_token(user)}
    return issue_otp_challenge(db, user)


@app.post("/api/v1/auth/register", response_model=OTPChallengeResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterInput, db: Session = Depends(get_db)):
    ensure_otp_delivery_configured()
    role = Role(payload.role)
    profile_type = {
        Role.LANDLORD: Landlord,
        Role.AGENCY: Agency,
        Role.TENANT: Tenant,
    }[role]
    account = User(
        email=str(payload.email).lower(),
        password_hash=hash_password(payload.password),
        role=role,
    )
    profile = profile_type(
        name=payload.name.strip(),
        phone=payload.phone.strip(),
        user=account,
    )
    db.add(profile)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise bad_request("An account with this email already exists.", 409)
    challenge = issue_otp_challenge(db, account)
    record_activity(
        db,
        account,
        "registered",
        "users",
        account.id,
        "Created a verified rental portal account.",
    )
    db.commit()
    return challenge


@app.post("/api/v1/auth/verify-otp", response_model=TokenResponse)
def verify_otp(payload: OTPVerifyInput, db: Session = Depends(get_db)):
    challenge = db.scalar(
        select(OTPChallenge)
        .where(OTPChallenge.id == payload.challenge_id)
        .with_for_update()
    )
    now = datetime.now(timezone.utc)
    if (
        not challenge
        or challenge.consumed_at is not None
        or challenge.attempts >= settings.otp_max_attempts
    ):
        raise bad_request("Verification code is invalid or expired.", 401)
    expires_at = challenge.expires_at
    expires_at = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at.astimezone(timezone.utc)
    if expires_at <= now:
        raise bad_request("Verification code is invalid or expired.", 401)

    challenge.attempts += 1
    if not hmac.compare_digest(challenge.code_hash, otp_code_hash(challenge.id, payload.code)):
        if challenge.attempts >= settings.otp_max_attempts:
            challenge.consumed_at = now
        db.commit()
        raise bad_request("Verification code is invalid or expired.", 401)

    user = db.get(User, challenge.user_id)
    if not user or not user.is_active:
        challenge.consumed_at = now
        db.commit()
        raise bad_request("Verification code is invalid or expired.", 401)

    challenge.consumed_at = now
    db.commit()
    return {"access_token": create_access_token(user, otp_verified=True)}


@app.get("/api/v1/auth/me", response_model=UserRead)
def current_user(user: CurrentUser):
    return {"id": user.id, "email": user.email, "role": user.role.value}


@app.post("/api/v1/auth/change-password")
def change_password(
    payload: PasswordChange,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise bad_request("Current password is incorrect.", 400)
    user.password_hash = hash_password(payload.new_password)
    record_activity(db, user, "changed_password", "users", user.id, "Changed account password.")
    db.commit()
    return {"message": "Password updated."}


@app.get("/api/v1/notifications")
def list_notifications(user: CurrentUser, db: Session = Depends(get_db)):
    generate_rental_reminders(db, date.today())
    db.commit()
    notifications = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
    ).all()
    return [
        {
            "id": item.id,
            "title": item.title,
            "message": item.message,
            "resource_type": item.resource_type,
            "resource_id": item.resource_id,
            "read_at": item.read_at,
            "created_at": item.created_at,
        }
        for item in notifications
    ]


@app.patch("/api/v1/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
        )
    )
    if not notification:
        raise bad_request("Notification not found.", 404)
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.commit()
    return {"id": notification.id, "read_at": notification.read_at}


@app.get("/api/v1/dashboard", response_model=DashboardResponse)
def dashboard(user: CurrentUser, db: Session = Depends(get_db)):
    payment_summary = []
    tenant_rent_accounts: list[dict[str, Any]] = []
    if user.role == Role.ADMIN:
        totals_by_status = {
            payment_status: {
                "status": payment_status.value,
                "count": 0,
                "amount": Decimal("0.00"),
            }
            for payment_status in PaymentStatus
        }
        aggregates = db.execute(
            select(
                Payment.status,
                func.count(Payment.id),
                func.coalesce(func.sum(Payment.amount), 0),
            ).group_by(Payment.status)
        )
        for payment_status, count, amount in aggregates:
            totals_by_status[payment_status].update(count=count, amount=amount)
        payment_summary = list(totals_by_status.values())
        records = []
        rent_total = totals_by_status[PaymentStatus.COMPLETED]["amount"]
    else:
        records = visible_records(db, "payments", user)
        completed = [payment for payment in records if payment.status == PaymentStatus.COMPLETED]
        rent_total = sum(
            (
                payment.landlord_amount if user.role == Role.LANDLORD else payment.amount
                for payment in completed
            ),
            Decimal("0.00"),
        )
    properties = visible_records(db, "properties", user)
    units = visible_records(db, "units", user)
    leases = visible_records(db, "leases", user)
    active_leases = [lease for lease in leases if lease.status == LeaseStatus.ACTIVE]
    if user.role == Role.TENANT:
        today = date.today()
        tenant_rent_accounts = [
            rent_account_summary(db, lease, today)
            for lease in active_leases
            if lease.start_date <= today and (lease.end_date is None or lease.end_date >= today)
        ]
    recent = sorted(records, key=lambda payment: payment.paid_at, reverse=True)[:6]
    return {
        "properties": len(properties),
        "units": len(units),
        "active_tenants": (
            len(active_leases)
            if user.role == Role.TENANT
            else len({lease.tenant_id for lease in active_leases})
        ),
        "rent_collected": rent_total,
        "recent_payments": [serialize_resource(db, "payments", item, user.role) for item in recent],
        "payment_summary": payment_summary,
        "tenant_rent_accounts": tenant_rent_accounts,
    }


@app.get("/api/v1/landlord-statements")
def landlord_monthly_statement(
    year: int,
    month: int,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.LANDLORD:
        raise bad_request("Monthly statements are available only to landlords.", 403)
    if month < 1 or month > 12 or year < 2000 or year > date.today().year:
        raise bad_request("Select a valid statement month.", 422)
    landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
    if not landlord:
        raise bad_request("Landlord profile not found.", 404)
    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    start_at = datetime.combine(start_date, datetime.min.time(), timezone.utc)
    end_at = datetime.combine(end_date, datetime.min.time(), timezone.utc)
    payments = db.scalars(
        select(Payment)
        .join(Lease)
        .join(Unit)
        .join(Property)
        .where(
            Property.landlord_id == landlord.id,
            Payment.status == PaymentStatus.COMPLETED,
            Payment.paid_at >= start_at,
            Payment.paid_at < end_at,
        )
        .order_by(Payment.paid_at)
    ).all()
    expenses = db.scalars(
        select(TenantRequest)
        .join(Lease)
        .join(Unit)
        .join(Property)
        .where(
            Property.landlord_id == landlord.id,
            TenantRequest.request_type == TenantRequestType.MAINTENANCE,
            TenantRequest.status == TenantRequestStatus.RESOLVED,
            TenantRequest.maintenance_responsibility.in_(
                [MaintenanceResponsibility.LANDLORD, MaintenanceResponsibility.SHARED]
            ),
            TenantRequest.actual_cost.is_not(None),
            TenantRequest.resolved_at >= start_at,
            TenantRequest.resolved_at < end_at,
        )
        .order_by(TenantRequest.resolved_at)
    ).all()
    gross_collected = sum((payment.amount for payment in payments), Decimal("0.00"))
    commission = sum((payment.commission_amount for payment in payments), Decimal("0.00"))
    landlord_income = sum((payment.landlord_amount for payment in payments), Decimal("0.00"))
    repair_expenses = sum((request.actual_cost or Decimal("0.00") for request in expenses), Decimal("0.00"))
    return {
        "year": year,
        "month": month,
        "period_start": start_date,
        "period_end": end_date - timedelta(days=1),
        "gross_collected": gross_collected,
        "agency_commission": commission,
        "landlord_income": landlord_income,
        "maintenance_expenses": repair_expenses,
        "net_after_maintenance": landlord_income - repair_expenses,
        "payments": [
            serialize_resource(db, "payments", payment, Role.LANDLORD)
            for payment in payments
        ],
        "expenses": [
            {
                "id": request.id,
                "property_name": request.lease.unit.property.name,
                "unit_number": request.lease.unit.unit_number,
                "subject": request.subject,
                "responsibility": request.maintenance_responsibility.value,
                "actual_cost": request.actual_cost,
                "resolved_at": request.resolved_at,
            }
            for request in expenses
        ],
    }


@app.get("/api/v1/directory/{resource}")
def list_directory(resource: str, user: CurrentUser, db: Session = Depends(get_db)):
    rows = visible_records(db, resource, user)
    return [serialize_resource(db, resource, row, user.role) for row in rows]


@app.post("/api/v1/directory/{resource}", status_code=status.HTTP_201_CREATED)
def create_directory(
    resource: str,
    payload: dict[str, Any],
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if resource == "payments" and user.role == Role.AGENCY:
        data = PaymentCreate.model_validate(payload)
        lease = db.get(Lease, data.lease_id)
        if not lease or lease.status != LeaseStatus.ACTIVE:
            raise bad_request("An active lease is required.")
        payment_date = data.paid_at.date()
        if payment_date < lease.start_date or (lease.end_date and payment_date > lease.end_date):
            raise bad_request("The payment date must fall within the selected lease dates.")
        if data.paid_at > datetime.now(timezone.utc):
            raise bad_request("A rent payment cannot be dated in the future.")
        agreement = agreement_for_payment(db, lease.unit_id, payment_date)
        if user.role == Role.AGENCY:
            agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
            if not agreement or not agency or agreement.agency_id != agency.id:
                raise bad_request("This payment is outside your active management agreements.", 403)
        rate = agreement.commission_rate if agreement else Decimal("0.00")
        commission = (data.amount * rate / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        payment = Payment(
            lease_id=lease.id,
            amount=data.amount,
            commission_rate=rate,
            commission_amount=commission,
            landlord_amount=data.amount - commission,
            paid_at=data.paid_at,
            method=data.method,
            provider=PaymentProvider.MANUAL,
            status=PaymentStatus.COMPLETED,
            reference=data.reference,
            recorded_by_id=user.id,
        )
        db.add(payment)
        db.flush()
        create_notification(
            db,
            lease.tenant.user_id,
            "Payment recorded",
            f"Your KES {payment.amount} rent payment was recorded.",
            "payments",
            payment.id,
        )
    elif resource == "payments" and user.role == Role.TENANT:
        data = TenantPaymentInitiate.model_validate(payload)
        tenant = db.scalar(select(Tenant).where(Tenant.user_id == user.id))
        lease = db.get(Lease, data.lease_id)
        today = datetime.now(timezone.utc).date()
        if (
            not tenant
            or not lease
            or lease.tenant_id != tenant.id
            or lease.status != LeaseStatus.ACTIVE
            or lease.start_date > today
            or (lease.end_date and lease.end_date < today)
        ):
            raise bad_request("Choose your current active lease.", 403)
        agreement = agreement_for_payment(db, lease.unit_id, today)
        if not agreement:
            raise bad_request("Rent payments are not enabled because this unit has no active agency agreement.", 403)
        phone = normalize_ke_phone(data.payer_phone) if data.method == PaymentMethod.MPESA and data.payer_phone else None
        if data.method == PaymentMethod.MPESA:
            daraja_configuration()
            if data.amount != data.amount.to_integral_value():
                raise bad_request("M-Pesa payments must be entered as a whole number of Kenya shillings.")
        rate = agreement.commission_rate or Decimal("0.00")
        commission = (data.amount * rate / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        payment = Payment(
            lease_id=lease.id,
            amount=data.amount,
            commission_rate=rate,
            commission_amount=commission,
            landlord_amount=data.amount - commission,
            paid_at=datetime.now(timezone.utc),
            method=data.method,
            provider=PaymentProvider.DARAJA if data.method == PaymentMethod.MPESA else PaymentProvider.MANUAL,
            status=PaymentStatus.PENDING,
            reference=data.reference.strip() if data.reference else None,
            payer_phone=phone,
            recorded_by_id=user.id,
        )
        db.add(payment)
    elif resource == "payments":
        raise bad_request("Only an assigned agency or the tenant on the active lease can create rent payment records.", 403)
    elif resource == "tenant-requests" and user.role == Role.TENANT:
        data = TenantRequestCreate.model_validate(payload)
        tenant = db.scalar(select(Tenant).where(Tenant.user_id == user.id))
        lease = db.get(Lease, data.lease_id)
        today = date.today()
        if (
            not tenant
            or not lease
            or lease.tenant_id != tenant.id
            or lease.status != LeaseStatus.ACTIVE
            or lease.start_date > today
            or (lease.end_date and lease.end_date < today)
        ):
            raise bad_request("Choose your current active lease.", 403)
        agreement = agreement_for_payment(db, lease.unit_id, today)
        assigned_agency_id = agreement.agency_id if agreement else None
        assigned_landlord_id = None if agreement else lease.unit.property.landlord_id
        manager_user_id = (
            agreement.agency.user_id
            if agreement
            else lease.unit.property.landlord.user_id
        )
        request_record = TenantRequest(
            lease_id=lease.id,
            tenant_id=tenant.id,
            request_type=TenantRequestType(data.request_type),
            subject=data.subject,
            description=data.description,
            status=TenantRequestStatus.SUBMITTED,
            assigned_agency_id=assigned_agency_id,
            assigned_landlord_id=assigned_landlord_id,
        )
        db.add(request_record)
        db.flush()
        create_notification(
            db,
            manager_user_id,
            "New tenant request",
            f"{tenant.name}: {data.subject}",
            "tenant-requests",
            request_record.id,
        )
        profile = request_record
    elif resource == "inspections" and user.role in {
        Role.ADMIN,
        Role.AGENCY,
        Role.LANDLORD,
    }:
        data = InspectionCreate.model_validate(payload)
        lease = db.get(Lease, data.lease_id)
        if not lease:
            raise bad_request("Select an existing lease.")
        if user.role == Role.AGENCY:
            agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
            agreement = agreement_for_payment(db, lease.unit_id, data.inspection_date)
            if not agency or not agreement or agreement.agency_id != agency.id:
                raise bad_request("You can only inspect units under your management.", 403)
        elif user.role == Role.LANDLORD:
            landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
            if not landlord or lease.unit.property.landlord_id != landlord.id:
                raise bad_request("You can only inspect your own properties.", 403)
        profile = Inspection(
            **data.model_dump(),
            created_by_id=user.id,
        )
        db.add(profile)
    elif resource == "tenant-notices" and user.role in {Role.AGENCY, Role.LANDLORD}:
        data = TenantNoticeCreate.model_validate(payload)
        lease = db.get(Lease, data.lease_id)
        today = date.today()
        if (
            not lease
            or lease.status != LeaseStatus.ACTIVE
            or lease.start_date > today
            or (lease.end_date and lease.end_date < today)
        ):
            raise bad_request("Choose a current active lease.")
        if user.role == Role.AGENCY:
            agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
            agreement = agreement_for_payment(db, lease.unit_id, today)
            if not agency or not agreement or agreement.agency_id != agency.id:
                raise bad_request("You can only publish notices for a unit under your active management.", 403)
        else:
            landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
            if not landlord or lease.unit.property.landlord_id != landlord.id:
                raise bad_request("You can only publish notices for your own properties.", 403)
        notice = TenantNotice(
            lease_id=lease.id,
            created_by_id=user.id,
            title=data.title,
            body=data.body,
        )
        db.add(notice)
        db.flush()
        create_notification(
            db,
            lease.tenant.user_id,
            "New rental notice",
            data.title,
            "tenant-notices",
            notice.id,
        )
        profile = notice
    elif user.role == Role.LANDLORD and resource == "agreements":
        data = AgreementRequestCreate.model_validate(payload)
        unit = db.get(Unit, data.unit_id)
        agency = db.get(Agency, data.agency_id)
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        if not landlord or not unit or unit.property.landlord_id != landlord.id:
            raise bad_request("You can only request agency management for your own units.", 403)
        if not agency:
            raise bad_request("Select an existing agency.")
        if has_overlapping_agreement(
            db, unit.id, data.start_date, data.end_date
        ):
            raise bad_request("This unit already has an overlapping agency agreement.")
        profile = ManagementAgreement(
            unit_id=unit.id,
            agency_id=agency.id,
            commission_rate=None,
            status=AgreementStatus.PENDING_AGENCY,
            start_date=data.start_date,
            end_date=data.end_date,
        )
        db.add(profile)
    elif user.role == Role.LANDLORD and resource == "properties":
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        if not landlord:
            raise bad_request("A landlord profile is required to create properties.", 403)
        data = PropertyCreate.model_validate({**payload, "landlord_id": landlord.id})
        profile = Property(**data.model_dump())
        db.add(profile)
    elif user.role == Role.LANDLORD and resource == "units":
        data = UnitCreate.model_validate(payload)
        prop = db.get(Property, data.property_id)
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        if not landlord or not prop or prop.landlord_id != landlord.id:
            raise bad_request("You can only add units to your own properties.", 403)
        profile = Unit(**data.model_dump())
        db.add(profile)
    elif user.role == Role.AGENCY and resource == "leases":
        data = LeaseCreate.model_validate(payload)
        unit = db.get(Unit, data.unit_id)
        tenant = db.get(Tenant, data.tenant_id)
        agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
        if not unit or not tenant:
            raise bad_request("Select an existing tenant and unit.")
        agreement = agreement_for_payment(db, unit.id, data.start_date)
        if not agency or not agreement or agreement.agency_id != agency.id:
            raise bad_request("You can only confirm tenancies for units under your active management.", 403)
        active_unit_lease = db.scalar(
            select(Lease.id).where(
                Lease.unit_id == unit.id,
                Lease.status == LeaseStatus.ACTIVE,
            ).limit(1)
        )
        if active_unit_lease:
            raise bad_request("This unit already has an active lease.")
        active_tenant_lease = db.scalar(
            select(Lease.id).where(
                Lease.tenant_id == tenant.id,
                Lease.status == LeaseStatus.ACTIVE,
            ).limit(1)
        )
        if active_tenant_lease:
            raise bad_request("This tenant already has an active lease.")
        profile = Lease(**data.model_dump(), status=LeaseStatus.ACTIVE)
        unit.status = UnitStatus.OCCUPIED
        db.add(profile)
    else:
        if user.role != Role.ADMIN:
            raise bad_request("Administrator access is required to create records.", 403)
        if resource in {"landlords", "agencies", "tenants"}:
            data = PersonCreate.model_validate(payload)
            role = {"landlords": Role.LANDLORD, "agencies": Role.AGENCY, "tenants": Role.TENANT}[resource]
            profile_type = {"landlords": Landlord, "agencies": Agency, "tenants": Tenant}[resource]
            account = User(
                email=str(data.email).lower(),
                password_hash=hash_password(data.password),
                role=role,
            )
            profile = profile_type(name=data.name.strip(), phone=data.phone.strip(), user=account)
            db.add(profile)
        elif resource == "properties":
            data = PropertyCreate.model_validate(payload)
            if not db.get(Landlord, data.landlord_id):
                raise bad_request("Select an existing landlord.")
            profile = Property(**data.model_dump())
            db.add(profile)
        elif resource == "units":
            data = UnitCreate.model_validate(payload)
            if not db.get(Property, data.property_id):
                raise bad_request("Select an existing property.")
            profile = Unit(**data.model_dump())
            db.add(profile)
        elif resource == "agreements":
            data = AgreementCreate.model_validate(payload)
            if not db.get(Unit, data.unit_id) or not db.get(Agency, data.agency_id):
                raise bad_request("Select an existing unit and agency.")
            if has_overlapping_agreement(
                db, data.unit_id, data.start_date, data.end_date
            ):
                raise bad_request("This unit already has an overlapping agency agreement.")
            profile = ManagementAgreement(
                **data.model_dump(), status=AgreementStatus.ACTIVE
            )
            db.add(profile)
        elif resource == "leases":
            data = LeaseCreate.model_validate(payload)
            unit = db.get(Unit, data.unit_id)
            tenant = db.get(Tenant, data.tenant_id)
            if not unit or not tenant:
                raise bad_request("Select an existing unit and tenant.")
            active_lease = db.scalar(
                select(Lease).where(Lease.unit_id == unit.id, Lease.status == LeaseStatus.ACTIVE).limit(1)
            )
            if active_lease:
                raise bad_request("This unit already has an active lease.")
            profile = Lease(**data.model_dump(), status=LeaseStatus.ACTIVE)
            unit.status = UnitStatus.OCCUPIED
            db.add(profile)
        else:
            raise bad_request("Unknown resource.", 404)

    record = payment if resource == "payments" else profile
    try:
        db.flush()
        record_activity(
            db,
            user,
            "created",
            resource,
            record.id,
            f"Created a {resource.replace('-', ' ')} record.",
        )
        db.commit()
        db.refresh(record)
    except IntegrityError as error:
        db.rollback()
        raise bad_request("Could not save this record. Check for duplicate email, reference, or unit number.")
    if resource == "payments" and user.role == Role.TENANT and payment.method == PaymentMethod.MPESA:
        try:
            checkout = daraja_stk_push(payment.payer_phone or "", payment.amount, payment.lease.unit.unit_number)
        except HTTPException:
            payment.status = PaymentStatus.FAILED
            db.commit()
            raise
        payment.checkout_request_id = checkout["checkout_request_id"]
        payment.merchant_request_id = checkout["merchant_request_id"]
        try:
            db.commit()
            db.refresh(payment)
        except IntegrityError as error:
            db.rollback()
            raise bad_request("Could not save the M-Pesa checkout reference.", 409) from error
    return serialize_resource(db, resource, record, user.role)


@app.post("/api/v1/directory/agreements/{agreement_id}/agency-response")
def respond_to_agreement_as_agency(
    agreement_id: str,
    payload: AgreementAgencyResponse,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.AGENCY:
        raise bad_request("Only the requested agency can respond to this agreement.", 403)
    agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
    agreement = db.get(ManagementAgreement, agreement_id)
    if not agency or not agreement or agreement.agency_id != agency.id:
        raise bad_request("Agreement not found.", 404)
    if agreement.status != AgreementStatus.PENDING_AGENCY:
        raise bad_request("This agreement is no longer awaiting an agency response.", 409)

    if payload.decision == "decline":
        agreement.status = AgreementStatus.DECLINED
    else:
        if has_overlapping_agreement(
            db,
            agreement.unit_id,
            agreement.start_date,
            agreement.end_date,
            exclude_id=agreement.id,
        ):
            raise bad_request("This unit already has an overlapping agency agreement.")
        agreement.commission_rate = payload.commission_rate
        agreement.status = AgreementStatus.PENDING_LANDLORD
    record_activity(
        db,
        user,
        "responded",
        "agreements",
        agreement.id,
        f"Agency {payload.decision} the management request.",
    )
    db.commit()
    db.refresh(agreement)
    return serialize_resource(db, "agreements", agreement)


@app.post("/api/v1/directory/agreements/{agreement_id}/landlord-approval")
def approve_agreement_as_landlord(
    agreement_id: str,
    payload: AgreementLandlordResponse,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.LANDLORD:
        raise bad_request("Only the owning landlord can approve this agreement.", 403)
    landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
    agreement = db.get(ManagementAgreement, agreement_id)
    if (
        not landlord
        or not agreement
        or agreement.unit.property.landlord_id != landlord.id
    ):
        raise bad_request("Agreement not found.", 404)
    if agreement.status != AgreementStatus.PENDING_LANDLORD:
        raise bad_request("This agreement is not awaiting landlord approval.", 409)
    if agreement.commission_rate is None:
        raise bad_request("The agency must propose a commission rate first.", 409)
    if payload.decision == "decline":
        agreement.status = AgreementStatus.DECLINED
        record_activity(
            db,
            user,
            "declined",
            "agreements",
            agreement.id,
            "Declined the agency management proposal.",
        )
        db.commit()
        db.refresh(agreement)
        return serialize_resource(db, "agreements", agreement)
    if has_overlapping_agreement(
        db,
        agreement.unit_id,
        agreement.start_date,
        agreement.end_date,
        exclude_id=agreement.id,
    ):
        raise bad_request("This unit already has an overlapping agency agreement.")

    agreement.status = AgreementStatus.ACTIVE
    record_activity(
        db,
        user,
        "approved",
        "agreements",
        agreement.id,
        "Approved and activated the agency management agreement.",
    )
    db.commit()
    db.refresh(agreement)
    return serialize_resource(db, "agreements", agreement)


@app.patch("/api/v1/directory/{resource}/{record_id}")
def update_directory(
    resource: str,
    record_id: str,
    payload: dict[str, Any],
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    models = {
        "landlords": Landlord,
        "agencies": Agency,
        "tenants": Tenant,
        "properties": Property,
        "units": Unit,
        "agreements": ManagementAgreement,
        "leases": Lease,
    }
    model = models.get(resource)
    if model is None:
        raise bad_request("Record not found.", 404)
    landlord_manages_resource = user.role == Role.LANDLORD and resource in {"properties", "units"}
    if user.role != Role.ADMIN and not landlord_manages_resource:
        raise bad_request("You do not have permission to update this resource.", 403)
    record = db.get(model, record_id) if model else None
    if not record:
        raise bad_request("Record not found.", 404)
    if landlord_manages_resource:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        record_landlord_id = record.landlord_id if resource == "properties" else record.property.landlord_id
        if not landlord or record_landlord_id != landlord.id:
            raise bad_request("Record not found.", 404)
    allowed = {
        "landlords": {"name", "phone"},
        "agencies": {"name", "phone"},
        "tenants": {"name", "phone"},
        "properties": {"name", "address", "county"},
        "units": {"unit_number", "bedrooms", "rent_amount", "status"},
        "agreements": {"commission_rate", "start_date", "end_date"},
        "leases": {"monthly_rent", "rent_due_day", "start_date", "end_date", "status"},
    }[resource]
    update_models = {
        "landlords": LandlordUpdate,
        "agencies": AgencyUpdate,
        "tenants": TenantUpdate,
        "properties": PropertyUpdate,
        "units": UnitUpdate,
        "agreements": AgreementUpdate,
        "leases": LeaseUpdate,
    }
    if not payload:
        raise bad_request("Provide at least one field to update.")
    if set(payload) - allowed:
        raise bad_request("One or more fields cannot be updated.")
    updates = update_models[resource].model_validate(payload).model_dump(exclude_unset=True)
    if any(value is None and key != "end_date" for key, value in updates.items()):
        raise bad_request("Only an end date can be cleared.")
    if resource == "agreements":
        updated_start = updates.get("start_date", record.start_date)
        updated_end = updates.get("end_date", record.end_date)
        if updated_end and updated_end < updated_start:
            raise bad_request("Agreement end date must be on or after its start date.")
        if has_overlapping_agreement(
            db,
            record.unit_id,
            updated_start,
            updated_end,
            exclude_id=record.id,
        ):
            raise bad_request("This unit already has an overlapping agency agreement.")
    if resource == "leases":
        updated_start = updates.get("start_date", record.start_date)
        updated_end = updates.get("end_date", record.end_date)
        if updated_end and updated_end < updated_start:
            raise bad_request("Lease end date must be on or after its start date.")
    for key, value in updates.items():
        setattr(record, key, value)
    if resource == "leases" and "status" in updates:
        record.unit.status = (
            UnitStatus.OCCUPIED
            if record.status == LeaseStatus.ACTIVE
            else UnitStatus.VACANT
        )
    try:
        record_activity(
            db,
            user,
            "updated",
            resource,
            record.id,
            f"Updated a {resource.replace('-', ' ')} record.",
        )
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise bad_request("Could not update this record. Check the values and try again.")
    return serialize_resource(db, resource, record, user.role)


@app.delete("/api/v1/directory/{resource}/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_directory(
    resource: str,
    record_id: str,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    models = {
        "landlords": Landlord,
        "agencies": Agency,
        "tenants": Tenant,
        "properties": Property,
        "units": Unit,
        "agreements": ManagementAgreement,
        "leases": Lease,
    }
    model = models.get(resource)
    if model is None:
        raise bad_request("Record not found.", 404)
    landlord_manages_resource = user.role == Role.LANDLORD and resource in {"properties", "units"}
    if user.role != Role.ADMIN and not landlord_manages_resource:
        raise bad_request("You do not have permission to delete this resource.", 403)
    record = db.get(model, record_id) if model else None
    if not record:
        raise bad_request("Record not found.", 404)
    if landlord_manages_resource:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        record_landlord_id = record.landlord_id if resource == "properties" else record.property.landlord_id
        if not landlord or record_landlord_id != landlord.id:
            raise bad_request("Record not found.", 404)
    try:
        if resource in {"landlords", "agencies", "tenants"}:
            account = record.user
            db.delete(record)
            db.flush()
            db.delete(account)
        else:
            db.delete(record)
        record_activity(
            db,
            user,
            "deleted",
            resource,
            record_id,
            f"Deleted a {resource.replace('-', ' ')} record.",
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise bad_request("This record has related records and cannot be deleted.")


@app.patch("/api/v1/tenant-requests/{request_id}")
def update_tenant_request(
    request_id: str,
    payload: TenantRequestDecision,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    request_record = db.get(TenantRequest, request_id)
    if not request_record:
        raise bad_request("Tenant request not found.", 404)
    assigned = False
    if user.role == Role.AGENCY and request_record.assigned_agency_id:
        agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
        assigned = bool(agency and agency.id == request_record.assigned_agency_id)
    elif user.role == Role.LANDLORD and request_record.assigned_landlord_id:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        assigned = bool(landlord and landlord.id == request_record.assigned_landlord_id)
    if not assigned:
        raise bad_request("Only the assigned property manager can respond to this request.", 403)
    if request_record.status in {
        TenantRequestStatus.RESOLVED,
        TenantRequestStatus.ACCEPTED,
        TenantRequestStatus.DECLINED,
        TenantRequestStatus.CLOSED,
    }:
        raise bad_request("This request is already closed.", 409)
    next_status = TenantRequestStatus(payload.status)
    work_order_fields = (
        payload.contractor_name,
        payload.contractor_phone,
        payload.scheduled_at,
        payload.actual_cost,
        payload.completion_notes,
    )
    if request_record.request_type != TenantRequestType.MAINTENANCE and any(
        value is not None for value in work_order_fields
    ):
        raise bad_request("Work-order details are only valid for maintenance issues.")
    if request_record.request_type == TenantRequestType.MAINTENANCE:
        if next_status in {TenantRequestStatus.ACCEPTED, TenantRequestStatus.DECLINED}:
            raise bad_request("Maintenance issues must be started, resolved or closed.")
        if next_status in {
            TenantRequestStatus.IN_PROGRESS,
            TenantRequestStatus.RESOLVED,
            TenantRequestStatus.CLOSED,
        }:
            if request_record.maintenance_responsibility is None:
                raise bad_request("Triage the maintenance issue and assign responsibility first.", 409)
            if request_record.maintenance_responsibility == MaintenanceResponsibility.UNDETERMINED:
                raise bad_request("Determine who is responsible before work can proceed.", 409)
            if (
                request_record.maintenance_responsibility
                in {MaintenanceResponsibility.LANDLORD, MaintenanceResponsibility.SHARED}
                and request_record.owner_approval_status != OwnerApprovalStatus.APPROVED
            ):
                raise bad_request("The landlord must approve this estimate before work can proceed.", 409)
        if next_status == TenantRequestStatus.RESOLVED:
            if (
                request_record.maintenance_responsibility
                in {MaintenanceResponsibility.LANDLORD, MaintenanceResponsibility.SHARED}
                and request_record.estimated_cost is not None
                and payload.actual_cost is not None
                and payload.actual_cost > request_record.estimated_cost
            ):
                raise bad_request(
                    "The final landlord cost exceeds the approved estimate. Revise and reapprove the estimate first.",
                    409,
                )
            request_record.actual_cost = payload.actual_cost
            request_record.completion_notes = payload.completion_notes
            request_record.resolved_at = datetime.now(timezone.utc)
        if payload.contractor_name is not None:
            request_record.contractor_name = payload.contractor_name
        if payload.contractor_phone is not None:
            request_record.contractor_phone = payload.contractor_phone
        if payload.scheduled_at is not None:
            request_record.scheduled_at = payload.scheduled_at
    elif next_status in {TenantRequestStatus.RESOLVED}:
        raise bad_request("Renewal and move-out requests must be accepted or declined.")
    request_record.status = next_status
    if payload.response is not None:
        request_record.response = payload.response
    create_notification(
        db,
        request_record.tenant.user_id,
        "Your rental request was updated",
        payload.response or f"Status: {next_status.value.replace('_', ' ')}",
        "tenant-requests",
        request_record.id,
    )
    record_activity(
        db,
        user,
        "updated",
        "tenant-requests",
        request_record.id,
        f"Updated maintenance/request status to {next_status.value.replace('_', ' ')}.",
    )
    db.commit()
    return serialize_resource(db, "tenant-requests", request_record, user.role)


@app.patch("/api/v1/tenant-requests/{request_id}/maintenance-triage")
def triage_maintenance_request(
    request_id: str,
    payload: MaintenanceTriageInput,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    request_record = db.get(TenantRequest, request_id)
    if not request_record:
        raise bad_request("Tenant request not found.", 404)
    assigned = False
    is_assigned_landlord = False
    if user.role == Role.AGENCY and request_record.assigned_agency_id:
        agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
        assigned = bool(agency and agency.id == request_record.assigned_agency_id)
    elif user.role == Role.LANDLORD and request_record.assigned_landlord_id:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        assigned = bool(landlord and landlord.id == request_record.assigned_landlord_id)
        is_assigned_landlord = assigned
    if not assigned:
        raise bad_request("Only the assigned property manager can triage this request.", 403)
    if request_record.request_type != TenantRequestType.MAINTENANCE:
        raise bad_request("Responsibility can only be assigned to maintenance issues.", 400)
    if request_record.status not in {
        TenantRequestStatus.SUBMITTED,
        TenantRequestStatus.IN_PROGRESS,
    }:
        raise bad_request("Only open maintenance issues can be triaged.", 409)
    if request_record.owner_approval_status == OwnerApprovalStatus.PENDING:
        raise bad_request("This estimate is already waiting for landlord approval.", 409)

    responsibility = payload.responsibility
    needs_owner_approval = responsibility in {
        MaintenanceResponsibility.LANDLORD,
        MaintenanceResponsibility.SHARED,
    }
    if needs_owner_approval and not is_assigned_landlord:
        request_record.owner_approval_status = OwnerApprovalStatus.PENDING
        landlord_user = request_record.lease.unit.property.landlord.user
        estimate_label = (
            "owner share"
            if responsibility == MaintenanceResponsibility.SHARED
            else "estimated cost"
        )
        create_notification(
            db,
            landlord_user.id,
            "Maintenance estimate needs approval",
            f"{request_record.subject}: {estimate_label} KES {payload.estimated_cost}.",
            "tenant-requests",
            request_record.id,
        )
    elif needs_owner_approval:
        request_record.owner_approval_status = OwnerApprovalStatus.APPROVED
    else:
        request_record.owner_approval_status = OwnerApprovalStatus.NOT_REQUIRED

    request_record.maintenance_responsibility = responsibility
    request_record.estimated_cost = payload.estimated_cost
    if payload.response is not None:
        request_record.response = payload.response
    responsibility_text = responsibility.value.replace("_", " ")
    estimate_label = (
        "estimated landlord share"
        if responsibility == MaintenanceResponsibility.SHARED
        else "estimated cost"
    )
    tenant_message = (
        f"Your manager assessed this issue as {responsibility_text}; "
        f"{estimate_label}: KES {payload.estimated_cost}."
        if payload.estimated_cost is not None
        else f"Your manager assessed this issue as {responsibility_text}."
    )
    if request_record.owner_approval_status == OwnerApprovalStatus.PENDING:
        tenant_message += " It is waiting for landlord approval."
    if payload.response:
        tenant_message += f" {payload.response}"
    create_notification(
        db,
        request_record.tenant.user_id,
        "Maintenance issue assessed",
        tenant_message,
        "tenant-requests",
        request_record.id,
    )
    record_activity(
        db,
        user,
        "triaged",
        "tenant-requests",
        request_record.id,
        "Assessed maintenance responsibility and cost.",
    )
    db.commit()
    return serialize_resource(db, "tenant-requests", request_record, user.role)


@app.patch("/api/v1/tenant-requests/{request_id}/owner-approval")
def decide_maintenance_estimate(
    request_id: str,
    payload: MaintenanceOwnerApprovalInput,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.LANDLORD:
        raise bad_request("Only the property owner can approve a maintenance estimate.", 403)
    landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
    request_record = db.get(TenantRequest, request_id)
    if (
        not landlord
        or not request_record
        or request_record.lease.unit.property.landlord_id != landlord.id
    ):
        raise bad_request("Tenant request not found.", 404)
    if (
        request_record.request_type != TenantRequestType.MAINTENANCE
        or request_record.owner_approval_status != OwnerApprovalStatus.PENDING
    ):
        raise bad_request("This maintenance estimate is not awaiting your approval.", 409)

    approved = payload.decision == "approve"
    request_record.owner_approval_status = (
        OwnerApprovalStatus.APPROVED if approved else OwnerApprovalStatus.DECLINED
    )
    if payload.response is not None:
        request_record.response = payload.response
    if approved:
        message = payload.response or "The landlord approved the estimate."
    else:
        message = payload.response or "The landlord declined the estimate."
    create_notification(
        db,
        request_record.tenant.user_id,
        "Maintenance estimate approved" if approved else "Maintenance estimate declined",
        message,
        "tenant-requests",
        request_record.id,
    )
    if request_record.assigned_agency_id:
        agency = db.get(Agency, request_record.assigned_agency_id)
        if agency:
            create_notification(
                db,
                agency.user_id,
                "Maintenance estimate approved" if approved else "Maintenance estimate declined",
                f"{request_record.subject}: {message}",
                "tenant-requests",
                request_record.id,
            )
    record_activity(
        db,
        user,
        "approved" if approved else "declined",
        "tenant-requests",
        request_record.id,
        "Approved maintenance estimate." if approved else "Declined maintenance estimate.",
    )
    db.commit()
    return serialize_resource(db, "tenant-requests", request_record, user.role)


@app.patch("/api/v1/payments/{payment_id}/remittance")
def mark_remitted(
    payment_id: str,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.AGENCY:
        raise bad_request("Only the assigned agency can mark rent as remitted.", 403)
    payment = db.get(Payment, payment_id)
    if not payment:
        raise bad_request("Payment not found.", 404)
    agreement = agreement_for_payment(db, payment.lease.unit_id, payment.paid_at.date())
    agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
    if not agreement or not agency or agreement.agency_id != agency.id:
        raise bad_request("This payment is outside your management agreements.", 403)
    if payment.status != PaymentStatus.COMPLETED:
        raise bad_request("Only completed payments can be remitted.")
    payment.remitted_at = datetime.now(timezone.utc)
    record_activity(
        db,
        user,
        "remitted",
        "payments",
        payment.id,
        "Marked rent payment as remitted to the landlord.",
    )
    db.commit()
    return {"id": payment.id, "remitted_at": payment.remitted_at}


@app.patch("/api/v1/payments/{payment_id}/confirm")
def confirm_tenant_payment(
    payment_id: str,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if user.role != Role.AGENCY:
        raise bad_request("Only the assigned agency can confirm a tenant payment.", 403)
    payment = db.get(Payment, payment_id)
    if not payment:
        raise bad_request("Payment not found.", 404)
    if payment.status != PaymentStatus.PENDING or payment.provider != PaymentProvider.MANUAL:
        raise bad_request("Only pending bank, cash or other payment submissions can be confirmed.")
    agreement = agreement_for_payment(db, payment.lease.unit_id, payment.paid_at.date())
    agency = db.scalar(select(Agency).where(Agency.user_id == user.id))
    if not agreement or not agency or agreement.agency_id != agency.id:
        raise bad_request("This payment is outside your management agreements.", 403)
    payment.status = PaymentStatus.COMPLETED
    create_notification(
        db,
        payment.lease.tenant.user_id,
        "Payment confirmed",
        f"Your KES {payment.amount} payment has been confirmed.",
        "payments",
        payment.id,
    )
    record_activity(
        db,
        user,
        "confirmed",
        "payments",
        payment.id,
        "Confirmed tenant rent payment.",
    )
    db.commit()
    return serialize_resource(db, "payments", payment)


@app.post("/api/v1/payments/daraja/callback")
def daraja_callback(payload: dict[str, Any], db: Session = Depends(get_db)):
    body = payload.get("Body")
    stk_callback = body.get("stkCallback") if isinstance(body, dict) else None
    if not isinstance(stk_callback, dict):
        raise bad_request("Invalid M-Pesa callback.")
    checkout_request_id = stk_callback.get("CheckoutRequestID")
    if not isinstance(checkout_request_id, str) or not checkout_request_id:
        raise bad_request("M-Pesa callback is missing its checkout reference.")
    payment = db.scalar(
        select(Payment).where(Payment.checkout_request_id == checkout_request_id)
    )
    if not payment or payment.provider != PaymentProvider.DARAJA:
        logger.warning("Received M-Pesa callback for an unknown checkout reference.")
        return {"ResultCode": 0, "ResultDesc": "Accepted"}
    if payment.status != PaymentStatus.PENDING:
        return {"ResultCode": 0, "ResultDesc": "Already processed"}

    payment.callback_payload = payload
    db.commit()
    if (
        stk_callback.get("MerchantRequestID")
        and payment.merchant_request_id
        and stk_callback["MerchantRequestID"] != payment.merchant_request_id
    ):
        return {"ResultCode": 0, "ResultDesc": "Callback reference did not match"}
    if str(stk_callback.get("ResultCode")) != "0":
        payment.status = PaymentStatus.FAILED
        create_notification(
            db,
            payment.lease.tenant.user_id,
            "M-Pesa payment failed",
            "The M-Pesa checkout did not complete. You can try again from Rent payments.",
            "payments",
            payment.id,
        )
        record_activity(
            db,
            None,
            "failed",
            "payments",
            payment.id,
            "Daraja reported an unsuccessful M-Pesa payment.",
        )
        db.commit()
        return {"ResultCode": 0, "ResultDesc": "Payment failed"}

    query = daraja_stk_query(checkout_request_id)
    if query.get("CheckoutRequestID") != checkout_request_id:
        raise bad_request("Could not verify the M-Pesa checkout reference.", 502)
    if str(query.get("ResultCode")) != "0":
        if query.get("ResultCode") is None:
            raise bad_request("M-Pesa has not confirmed the checkout result yet.", 503)
        payment.status = PaymentStatus.FAILED
        create_notification(
            db,
            payment.lease.tenant.user_id,
            "M-Pesa payment failed",
            "The M-Pesa checkout was not completed.",
            "payments",
            payment.id,
        )
        record_activity(
            db,
            None,
            "failed",
            "payments",
            payment.id,
            "Daraja verification reported an unsuccessful M-Pesa payment.",
        )
        db.commit()
        return {"ResultCode": 0, "ResultDesc": "Payment not completed"}

    callback_metadata = stk_callback.get("CallbackMetadata")
    items = callback_metadata.get("Item") if isinstance(callback_metadata, dict) else None
    metadata = {
        item.get("Name"): item.get("Value")
        for item in items or []
        if isinstance(item, dict) and isinstance(item.get("Name"), str)
    }
    try:
        callback_amount = Decimal(str(metadata["Amount"]))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        callback_amount = Decimal("-1")
    receipt = metadata.get("MpesaReceiptNumber")
    if callback_amount != payment.amount or not isinstance(receipt, str) or not receipt:
        payment.status = PaymentStatus.FAILED
        record_activity(
            db,
            None,
            "failed",
            "payments",
            payment.id,
            "M-Pesa callback details did not match the payment.",
        )
        db.commit()
        return {"ResultCode": 0, "ResultDesc": "Payment details did not match"}

    payment.reference = receipt
    payment.status = PaymentStatus.COMPLETED
    create_notification(
        db,
        payment.lease.tenant.user_id,
        "Payment confirmed",
        f"Your M-Pesa payment of KES {payment.amount} was confirmed.",
        "payments",
        payment.id,
    )
    record_activity(
        db,
        None,
        "confirmed",
        "payments",
        payment.id,
        "Daraja verified an M-Pesa payment.",
    )
    db.commit()
    return {"ResultCode": 0, "ResultDesc": "Accepted"}
