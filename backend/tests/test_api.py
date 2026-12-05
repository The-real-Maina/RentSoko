from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.config import settings
from app.main import app
from app.models import Role, User
from app.security import hash_password


@pytest.fixture
def client(monkeypatch) -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    monkeypatch.setattr("app.main.settings.admin_email", None)
    monkeypatch.setattr("app.main.settings.admin_password", None)

    def override_get_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    sent_codes: dict[str, str] = {}
    app.state.test_otp_codes = sent_codes

    def capture_otp(email: str, code: str):
        sent_codes[email.lower()] = code

    monkeypatch.setattr("app.main.send_email_otp", capture_otp)
    monkeypatch.setattr("app.main.ensure_email_delivery_configured", lambda: None)
    with Session(engine) as db:
        admin_user = User(
            email="admin@example.co.ke",
            password_hash=hash_password("admin-password-123"),
            role=Role.ADMIN,
        )
        db.add(admin_user)
        db.commit()
        app.state.test_admin_id = admin_user.id
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def sign_in(client: TestClient, email: str, password: str) -> str:
    challenge = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert challenge.status_code == 200, challenge.text
    if "access_token" in challenge.json():
        return challenge.json()["access_token"]
    code = client.app.state.test_otp_codes[email.lower()]
    verified = client.post(
        "/api/v1/auth/verify-otp",
        json={"challenge_id": challenge.json()["challenge_id"], "code": code},
    )
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def create_record(client: TestClient, resource: str, data: dict, token: str) -> dict:
    response = client.post(
        f"/api/v1/directory/{resource}",
        json=data,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_full_agency_rent_collection_and_commission(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    headers = {"Authorization": f"Bearer {admin}"}
    landlord = create_record(
        client,
        "landlords",
        {"name": "Amina Otieno", "email": "amina@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    agency = create_record(
        client,
        "agencies",
        {"name": "Kilele Property Managers", "email": "agency@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
        admin,
    )
    prop = create_record(
        client,
        "properties",
        {"landlord_id": landlord["id"], "name": "Acacia Court", "address": "Westlands, Nairobi", "county": "Nairobi"},
        admin,
    )
    unit = create_record(
        client,
        "units",
        {"property_id": prop["id"], "unit_number": "A-04", "bedrooms": 2, "rent_amount": "50000.00", "status": "vacant"},
        admin,
    )
    create_record(
        client,
        "agreements",
        {"unit_id": unit["id"], "agency_id": agency["id"], "commission_rate": "10.00", "start_date": "2026-01-01"},
        admin,
    )
    tenant = create_record(
        client,
        "tenants",
        {"name": "Brian Mwangi", "email": "brian@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    lease = create_record(
        client,
        "leases",
        {"tenant_id": tenant["id"], "unit_id": unit["id"], "start_date": "2026-01-01", "monthly_rent": "50000.00"},
        admin,
    )

    agency_token = sign_in(client, "agency@example.co.ke", "agency-pass-123")
    payment = create_record(
        client,
        "payments",
        {"lease_id": lease["id"], "amount": "1000.05", "paid_at": "2026-02-05T09:00:00Z", "method": "mpesa", "reference": "QWE123456"},
        agency_token,
    )
    assert payment["commission_amount"] == pytest.approx(100.01)
    assert payment["landlord_amount"] == pytest.approx(900.04)
    assert payment["agency_name"] == "Kilele Property Managers"
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    agency_payments = client.get("/api/v1/directory/payments", headers=agency_headers)
    assert agency_payments.status_code == 200
    assert len(agency_payments.json()) == 1
    remittance = client.patch(
        f"/api/v1/payments/{payment['id']}/remittance", headers=agency_headers
    )
    assert remittance.status_code == 200

    landlord_token = sign_in(client, "amina@example.co.ke", "landlord-pass-123")
    landlord_dashboard = client.get("/api/v1/dashboard", headers={"Authorization": f"Bearer {landlord_token}"})
    assert landlord_dashboard.status_code == 200
    assert float(landlord_dashboard.json()["rent_collected"]) == pytest.approx(900.04)
    admin_dashboard = client.get("/api/v1/dashboard", headers=headers)
    assert float(admin_dashboard.json()["rent_collected"]) == pytest.approx(1000.05)
    assert admin_dashboard.json()["recent_payments"] == []
    completed_summary = next(row for row in admin_dashboard.json()["payment_summary"] if row["status"] == "completed")
    assert completed_summary["count"] == 1
    assert float(completed_summary["amount"]) == pytest.approx(1000.05)
    assert client.get("/api/v1/directory/payments", headers=headers).status_code == 403
    assert client.post(
        "/api/v1/directory/payments",
        json={"lease_id": lease["id"], "amount": "1000", "paid_at": "2026-02-05T09:00:00Z", "method": "mpesa"},
        headers=headers,
    ).status_code == 403
    assert client.patch(f"/api/v1/payments/{payment['id']}/remittance", headers=headers).status_code == 403


def test_agency_cannot_view_or_record_for_another_agencys_agreement(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    landlord = create_record(
        client,
        "landlords",
        {"name": "Amina Otieno", "email": "amina@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    agencies = [
        create_record(
            client,
            "agencies",
            {"name": f"Agency {index}", "email": f"agency{index}@example.co.ke", "phone": f"072234567{index}", "password": f"agency-pass-{index}"},
            admin,
        )
        for index in (1, 2)
    ]
    prop = create_record(
        client,
        "properties",
        {"landlord_id": landlord["id"], "name": "Acacia Court", "address": "Nairobi"},
        admin,
    )
    unit = create_record(
        client,
        "units",
        {"property_id": prop["id"], "unit_number": "A-04", "bedrooms": 2, "rent_amount": "50000", "status": "vacant"},
        admin,
    )
    create_record(
        client,
        "agreements",
        {"unit_id": unit["id"], "agency_id": agencies[1]["id"], "commission_rate": "10", "start_date": "2026-01-01"},
        admin,
    )
    tenant = create_record(
        client,
        "tenants",
        {"name": "Brian Mwangi", "email": "brian@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    lease = create_record(
        client,
        "leases",
        {"tenant_id": tenant["id"], "unit_id": unit["id"], "start_date": "2026-01-01", "monthly_rent": "50000"},
        admin,
    )
    agency_two_token = sign_in(client, "agency2@example.co.ke", "agency-pass-2")
    create_record(
        client,
        "payments",
        {"lease_id": lease["id"], "amount": "20000", "paid_at": "2026-02-05T09:00:00Z", "method": "mpesa"},
        agency_two_token,
    )
    token = sign_in(client, "agency1@example.co.ke", "agency-pass-1")
    headers = {"Authorization": f"Bearer {token}"}
    rejected = client.post(
        "/api/v1/directory/payments",
        json={"lease_id": lease["id"], "amount": "20000", "paid_at": "2026-02-05T09:00:00Z", "method": "mpesa"},
        headers=headers,
    )
    assert rejected.status_code == 403
    assert client.get("/api/v1/directory/payments", headers=headers).json() == []
    assert client.get("/api/v1/dashboard", headers=headers).json()["rent_collected"] == "0.00"
    assert client.get("/api/v1/directory/landlords", headers=headers).json() == []


def test_role_access_is_scoped_and_non_admin_writes_are_denied(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    today = date.today()
    landlord_one = create_record(
        client,
        "landlords",
        {"name": "Landlord One", "email": "landlord1@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    landlord_two = create_record(
        client,
        "landlords",
        {"name": "Landlord Two", "email": "landlord2@example.co.ke", "phone": "0712345679", "password": "landlord-pass-123"},
        admin,
    )
    agency = create_record(
        client,
        "agencies",
        {"name": "Kilele Agency", "email": "kilele@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
        admin,
    )
    tenant_one = create_record(
        client,
        "tenants",
        {"name": "Tenant One", "email": "tenant1@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    tenant_two = create_record(
        client,
        "tenants",
        {"name": "Tenant Two", "email": "tenant2@example.co.ke", "phone": "0733345679", "password": "tenant-pass-123"},
        admin,
    )
    property_one = create_record(
        client,
        "properties",
        {"landlord_id": landlord_one["id"], "name": "Current Agency Property", "address": "Nairobi"},
        admin,
    )
    property_two = create_record(
        client,
        "properties",
        {"landlord_id": landlord_two["id"], "name": "Former Agency Property", "address": "Mombasa"},
        admin,
    )
    unit_one = create_record(
        client,
        "units",
        {"property_id": property_one["id"], "unit_number": "A1", "rent_amount": "30000"},
        admin,
    )
    unit_two = create_record(
        client,
        "units",
        {"property_id": property_two["id"], "unit_number": "B1", "rent_amount": "25000"},
        admin,
    )
    agreement_start = today - timedelta(days=30)
    expired_agreement_end = today - timedelta(days=1)
    create_record(
        client,
        "agreements",
        {"unit_id": unit_one["id"], "agency_id": agency["id"], "commission_rate": "8", "start_date": agreement_start.isoformat()},
        admin,
    )
    create_record(
        client,
        "agreements",
        {"unit_id": unit_two["id"], "agency_id": agency["id"], "commission_rate": "8", "start_date": (today - timedelta(days=10)).isoformat(), "end_date": expired_agreement_end.isoformat()},
        admin,
    )
    lease_one = create_record(
        client,
        "leases",
        {"tenant_id": tenant_one["id"], "unit_id": unit_one["id"], "start_date": agreement_start.isoformat(), "monthly_rent": "30000"},
        admin,
    )
    lease_two = create_record(
        client,
        "leases",
        {"tenant_id": tenant_two["id"], "unit_id": unit_two["id"], "start_date": (today - timedelta(days=10)).isoformat(), "end_date": (today + timedelta(days=10)).isoformat(), "monthly_rent": "25000"},
        admin,
    )
    agency_token = sign_in(client, "kilele@example.co.ke", "agency-pass-123")
    payment_one = create_record(
        client,
        "payments",
        {"lease_id": lease_one["id"], "amount": "30000", "paid_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), "method": "mpesa"},
        agency_token,
    )
    payment_two = create_record(
        client,
        "payments",
        {"lease_id": lease_two["id"], "amount": "25000", "paid_at": f"{(today - timedelta(days=2)).isoformat()}T12:00:00Z", "method": "mpesa"},
        agency_token,
    )

    admin_headers = {"Authorization": f"Bearer {admin}"}
    landlord = sign_in(client, "landlord1@example.co.ke", "landlord-pass-123")
    landlord_headers = {"Authorization": f"Bearer {landlord}"}
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    tenant = sign_in(client, "tenant2@example.co.ke", "tenant-pass-123")
    tenant_headers = {"Authorization": f"Bearer {tenant}"}

    assert {row["id"] for row in client.get("/api/v1/directory/properties", headers=admin_headers).json()} == {property_one["id"], property_two["id"]}
    assert [row["id"] for row in client.get("/api/v1/directory/properties", headers=landlord_headers).json()] == [property_one["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/payments", headers=landlord_headers).json()] == [payment_one["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/properties", headers=agency_headers).json()] == [property_one["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/units", headers=agency_headers).json()] == [unit_one["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/leases", headers=agency_headers).json()] == [lease_one["id"]]
    assert {row["id"] for row in client.get("/api/v1/directory/payments", headers=agency_headers).json()} == {payment_one["id"], payment_two["id"]}
    assert client.get("/api/v1/directory/landlords", headers=agency_headers).json() == []
    assert [row["id"] for row in client.get("/api/v1/directory/leases", headers=tenant_headers).json()] == [lease_two["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/payments", headers=tenant_headers).json()] == [payment_two["id"]]
    assert [row["id"] for row in client.get("/api/v1/directory/units", headers=tenant_headers).json()] == [unit_two["id"]]
    admin_dashboard = client.get("/api/v1/dashboard", headers=admin_headers)
    assert admin_dashboard.status_code == 200
    assert admin_dashboard.json()["recent_payments"] == []
    assert sum(row["count"] for row in admin_dashboard.json()["payment_summary"]) == 2
    assert client.get("/api/v1/directory/payments", headers=admin_headers).status_code == 403

    for token in (agency_token, tenant):
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/v1/directory/units", json={}, headers=headers).status_code == 403
        assert client.patch(
            f"/api/v1/directory/units/{unit_one['id']}", json={"status": "vacant"}, headers=headers
        ).status_code == 403
        assert client.delete(
            f"/api/v1/directory/units/{unit_one['id']}", headers=headers
        ).status_code == 403

    owned_property = client.post(
        "/api/v1/directory/properties",
        json={
            "landlord_id": landlord_two["id"],
            "name": "Landlord-created property",
            "address": "Nairobi",
        },
        headers=landlord_headers,
    )
    assert owned_property.status_code == 201
    assert owned_property.json()["landlord_id"] == landlord_one["id"]
    owned_unit = client.post(
        "/api/v1/directory/units",
        json={"property_id": owned_property.json()["id"], "unit_number": "L1", "rent_amount": "18000"},
        headers=landlord_headers,
    )
    assert owned_unit.status_code == 201
    assert client.post(
        "/api/v1/directory/units",
        json={"property_id": property_two["id"], "unit_number": "HACK", "rent_amount": "1"},
        headers=landlord_headers,
    ).status_code == 403
    assert client.patch(
        f"/api/v1/directory/properties/{property_two['id']}",
        json={"name": "Not yours"},
        headers=landlord_headers,
    ).status_code == 404
    assert client.patch(
        f"/api/v1/directory/units/{owned_unit.json()['id']}",
        json={"unit_number": "L2"},
        headers=landlord_headers,
    ).status_code == 200
    assert client.delete(
        f"/api/v1/directory/units/{owned_unit.json()['id']}", headers=landlord_headers
    ).status_code == 204
    assert client.delete(
        f"/api/v1/directory/properties/{owned_property.json()['id']}", headers=landlord_headers
    ).status_code == 204


def test_unauthenticated_requests_are_rejected(client: TestClient):
    response = client.get("/api/v1/dashboard")
    assert response.status_code == 401


def test_admin_can_remove_unused_profile_and_its_login(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    landlord = create_record(
        client,
        "landlords",
        {"name": "Temporary Landlord", "email": "temporary@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    deleted = client.delete(
        f"/api/v1/directory/landlords/{landlord['id']}",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert deleted.status_code == 204
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "temporary@example.co.ke", "password": "landlord-pass-123"},
    )
    assert login.status_code == 401


def test_frontend_development_origin_passes_cors_preflight(client: TestClient):
    response = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_registration_creates_role_account_and_signs_user_in(client: TestClient):
    registration = {
        "name": "New Landlord",
        "email": "new-landlord@example.co.ke",
        "phone": "0712345678",
        "password": "Tenant88",
        "role": "landlord",
    }
    response = client.post("/api/v1/auth/register", json=registration)
    assert response.status_code == 201
    assert "access_token" not in response.json()
    token_response = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "challenge_id": response.json()["challenge_id"],
            "code": client.app.state.test_otp_codes[registration["email"]],
        },
    )
    assert token_response.status_code == 200
    token = token_response.json()["access_token"]
    profile = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert profile.status_code == 200
    assert profile.json()["role"] == "landlord"
    assert profile.json()["email"] == registration["email"]

    duplicate = client.post("/api/v1/auth/register", json=registration)
    assert duplicate.status_code == 409
    short_registration = {**registration, "email": "short-password@example.co.ke", "password": "Tenant8"}
    assert client.post("/api/v1/auth/register", json=short_registration).status_code == 422


def test_otp_is_required_single_use_and_limited_to_five_attempts(client: TestClient, monkeypatch):
    monkeypatch.setattr("app.main.settings.otp_cooldown_seconds", 0)
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    tenant = create_record(
        client,
        "tenants",
        {"name": "OTP Tenant", "email": "otp-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    email = tenant["email"]
    challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "tenant-pass-123"},
    )
    challenge_id = challenge.json()["challenge_id"]
    code = client.app.state.test_otp_codes[email]
    wrong_code = "000000" if code != "000000" else "000001"

    for _ in range(5):
        rejected = client.post(
            "/api/v1/auth/verify-otp",
            json={"challenge_id": challenge_id, "code": wrong_code},
        )
        assert rejected.status_code == 401
    exhausted = client.post(
        "/api/v1/auth/verify-otp",
        json={"challenge_id": challenge_id, "code": code},
    )
    assert exhausted.status_code == 401

    next_challenge = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "tenant-pass-123"},
    )
    next_challenge_id = next_challenge.json()["challenge_id"]
    next_code = client.app.state.test_otp_codes[email]
    verified = client.post(
        "/api/v1/auth/verify-otp",
        json={"challenge_id": next_challenge_id, "code": next_code},
    )
    assert verified.status_code == 200
    replay = client.post(
        "/api/v1/auth/verify-otp",
        json={"challenge_id": next_challenge_id, "code": next_code},
    )
    assert replay.status_code == 401


def test_otp_request_cooldown_and_expiration(client: TestClient, monkeypatch):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    tenant = create_record(
        client,
        "tenants",
        {"name": "OTP Tenant", "email": "otp-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    email = tenant["email"]
    first = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "tenant-pass-123"},
    )
    assert first.status_code == 200
    throttled = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "tenant-pass-123"},
    )
    assert throttled.status_code == 429

    monkeypatch.setattr("app.main.settings.otp_cooldown_seconds", 0)
    monkeypatch.setattr("app.main.settings.otp_expire_minutes", 0)
    expired = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "tenant-pass-123"},
    )
    rejected = client.post(
        "/api/v1/auth/verify-otp",
        json={
            "challenge_id": expired.json()["challenge_id"],
            "code": client.app.state.test_otp_codes[email],
        },
    )
    assert rejected.status_code == 401


def test_login_requires_configured_email_delivery(client: TestClient, monkeypatch):
    def reject_unconfigured_delivery():
        raise HTTPException(status_code=503, detail="Email OTP is not configured.")

    monkeypatch.setattr("app.main.ensure_email_delivery_configured", reject_unconfigured_delivery)
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    create_record(
        client,
        "tenants",
        {"name": "OTP Tenant", "email": "otp-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "otp-tenant@example.co.ke", "password": "tenant-pass-123"},
    )
    assert response.status_code == 503
    assert "access_token" not in response.json()


def test_legacy_session_without_otp_is_rejected(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    tenant = create_record(
        client,
        "tenants",
        {"name": "OTP Tenant", "email": "otp-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    token = jwt.encode(
        {
            "sub": tenant["id"],
            "role": "tenant",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_admin_can_sign_in_without_email_otp(client: TestClient):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.co.ke", "password": "admin-password-123"},
    )
    assert response.status_code == 200
    assert "access_token" in response.json()
    assert "challenge_id" not in response.json()
    profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {response.json()['access_token']}"},
    )
    assert profile.status_code == 200
    assert profile.json()["role"] == "admin"


def test_registration_cannot_create_an_admin_account(client: TestClient):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Pretend Admin",
            "email": "pretend-admin@example.co.ke",
            "phone": "0712345678",
            "password": "PretendAdminPass123",
            "role": "admin",
        },
    )
    assert response.status_code == 422
