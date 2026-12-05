from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import hmac
import secrets
from typing import Any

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
    Landlord,
    Lease,
    LeaseStatus,
    ManagementAgreement,
    OTPChallenge,
    Payment,
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
    Property,
    Role,
    Tenant,
    Unit,
    UnitStatus,
    User,
)
from app.schemas import (
    AgreementCreate,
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
    UnitCreate,
    AgencyUpdate,
    AgreementUpdate,
    LandlordUpdate,
    LeaseUpdate,
    PropertyUpdate,
    TenantUpdate,
    UnitUpdate,
    UserRead,
)
from app.security import (
    CurrentUser,
    create_access_token,
    hash_password,
    verify_password,
)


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
)


def bad_request(message: str, code: int = 400) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def profile_email(user: User) -> str:
    return user.email


def serialize_resource(db: Session, resource: str, record: Any) -> dict[str, Any]:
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
            "status": record.status.value,
        }
    if resource == "payments":
        lease = record.lease
        agreement = agreement_for_payment(db, lease.unit_id, record.paid_at.date())
        return {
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
    raise bad_request("Unsupported resource.", 404)


def agreement_for_payment(db: Session, unit_id: str, paid_on: date) -> ManagementAgreement | None:
    return db.scalar(
        select(ManagementAgreement)
        .where(
            ManagementAgreement.unit_id == unit_id,
            ManagementAgreement.start_date <= paid_on,
            or_(ManagementAgreement.end_date.is_(None), ManagementAgreement.end_date >= paid_on),
        )
        .order_by(ManagementAgreement.start_date.desc(), ManagementAgreement.id.desc())
        .limit(1)
    )


def otp_code_hash(challenge_id: str, code: str) -> str:
    value = f"{challenge_id}:{code}".encode()
    return hmac.new(settings.jwt_secret.encode(), value, hashlib.sha256).hexdigest()


def issue_otp_challenge(db: Session, user: User) -> dict[str, Any]:
    ensure_email_delivery_configured()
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
    db.commit()

    send_email_otp(user.email, code)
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
    }
    if resource not in queries:
        raise bad_request("Unknown resource.", 404)
    statement = queries[resource]
    if user.role == Role.ADMIN:
        if resource == "payments":
            raise bad_request("Individual payment records are not available to system administrators.", 403)
        return db.scalars(statement.order_by(statement.column_descriptions[0]["entity"].id)).all()

    if user.role == Role.LANDLORD:
        landlord = db.scalar(select(Landlord).where(Landlord.user_id == user.id))
        if not landlord:
            return []
        if resource == "landlords":
            statement = statement.where(Landlord.id == landlord.id)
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
        elif resource == "units":
            today = date.today()
            statement = statement.where(
                exists(
                    select(ManagementAgreement.id).where(
                        ManagementAgreement.unit_id == Unit.id,
                        ManagementAgreement.agency_id == agency.id,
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
                        ManagementAgreement.start_date <= func.date(Payment.paid_at),
                        or_(
                            ManagementAgreement.end_date.is_(None),
                            ManagementAgreement.end_date >= func.date(Payment.paid_at),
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
    ensure_email_delivery_configured()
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
        db.commit()
        db.refresh(account)
    except IntegrityError:
        db.rollback()
        raise bad_request("An account with this email already exists.", 409)
    return issue_otp_challenge(db, account)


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
    db.commit()
    return {"message": "Password updated."}


@app.get("/api/v1/dashboard", response_model=DashboardResponse)
def dashboard(user: CurrentUser, db: Session = Depends(get_db)):
    payment_summary = []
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
        "recent_payments": [serialize_resource(db, "payments", item) for item in recent],
        "payment_summary": payment_summary,
    }


@app.get("/api/v1/directory/{resource}")
def list_directory(resource: str, user: CurrentUser, db: Session = Depends(get_db)):
    rows = visible_records(db, resource, user)
    return [serialize_resource(db, resource, row) for row in rows]


@app.post("/api/v1/directory/{resource}", status_code=status.HTTP_201_CREATED)
def create_directory(
    resource: str,
    payload: dict[str, Any],
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    if resource == "payments":
        if user.role != Role.AGENCY:
            raise bad_request("Only an assigned agency can record rent.", 403)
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
            existing = db.scalar(
                select(ManagementAgreement).where(
                    ManagementAgreement.unit_id == data.unit_id,
                    ManagementAgreement.start_date <= (data.end_date or date.max),
                    or_(
                        ManagementAgreement.end_date.is_(None),
                        ManagementAgreement.end_date >= data.start_date,
                    ),
                ).limit(1)
            )
            if existing:
                raise bad_request("This unit already has an overlapping agency agreement.")
            profile = ManagementAgreement(**data.model_dump())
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

    try:
        db.commit()
        db.refresh(profile if resource != "payments" else payment)
    except IntegrityError as error:
        db.rollback()
        raise bad_request("Could not save this record. Check for duplicate email, reference, or unit number.")
    record = payment if resource == "payments" else profile
    return serialize_resource(db, resource, record)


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
        "leases": {"monthly_rent", "start_date", "end_date", "status"},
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
        overlap = db.scalar(
            select(ManagementAgreement.id).where(
                ManagementAgreement.unit_id == record.unit_id,
                ManagementAgreement.id != record.id,
                ManagementAgreement.start_date <= (updated_end or date.max),
                or_(ManagementAgreement.end_date.is_(None), ManagementAgreement.end_date >= updated_start),
            ).limit(1)
        )
        if overlap:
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
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise bad_request("Could not update this record. Check the values and try again.")
    return serialize_resource(db, resource, record)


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
        db.commit()
    except IntegrityError:
        db.rollback()
        raise bad_request("This record has related records and cannot be deleted.")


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
    db.commit()
    return {"id": payment.id, "remitted_at": payment.remitted_at}
