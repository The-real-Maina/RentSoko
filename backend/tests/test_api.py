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
    monkeypatch.setattr("app.main.settings.app_env", "production")
    monkeypatch.setattr("app.main.settings.otp_log_to_console", False)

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


def test_tenant_payment_initiation_and_agency_confirmation(client: TestClient, monkeypatch):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    today = date.today()
    landlord = create_record(
        client,
        "landlords",
        {"name": "Amina Otieno", "email": "payments-landlord@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    agency = create_record(
        client,
        "agencies",
        {"name": "Kilele Property Managers", "email": "payments-agency@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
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
        {"unit_id": unit["id"], "agency_id": agency["id"], "commission_rate": "10.00", "start_date": (today - timedelta(days=5)).isoformat()},
        admin,
    )
    tenant = create_record(
        client,
        "tenants",
        {"name": "Brian Mwangi", "email": "payments-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    lease = create_record(
        client,
        "leases",
        {"tenant_id": tenant["id"], "unit_id": unit["id"], "start_date": (today - timedelta(days=5)).isoformat(), "monthly_rent": "50000.00"},
        admin,
    )
    tenant_token = sign_in(client, "payments-tenant@example.co.ke", "tenant-pass-123")
    tenant_headers = {"Authorization": f"Bearer {tenant_token}"}

    manual = client.post(
        "/api/v1/directory/payments",
        json={"lease_id": lease["id"], "amount": "5000", "method": "bank_transfer", "reference": "BANK-REF-01"},
        headers=tenant_headers,
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["status"] == "pending"
    assert manual.json()["provider"] == "manual"
    assert "commission_amount" not in manual.json()

    agency_token = sign_in(client, "payments-agency@example.co.ke", "agency-pass-123")
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    confirmed = client.patch(
        f"/api/v1/payments/{manual.json()['id']}/confirm", headers=agency_headers
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "completed"
    assert "commission_amount" in confirmed.json()

    monkeypatch.setattr("app.main.settings.daraja_consumer_key", "sandbox-key")
    monkeypatch.setattr("app.main.settings.daraja_consumer_secret", "sandbox-secret")
    monkeypatch.setattr("app.main.settings.daraja_shortcode", "174379")
    monkeypatch.setattr("app.main.settings.daraja_passkey", "sandbox-passkey")
    monkeypatch.setattr("app.main.settings.daraja_callback_url", "https://example.test/api/v1/payments/daraja/callback")
    checkout_ids = iter(("checkout-success", "checkout-failed"))
    monkeypatch.setattr(
        "app.main.daraja_stk_push",
        lambda _phone, _amount, _unit: {
            "checkout_request_id": next(checkout_ids),
            "merchant_request_id": "merchant-request",
        },
    )
    mpesa_payload = {"lease_id": lease["id"], "amount": "50000", "method": "mpesa", "payer_phone": "0712345678"}
    successful = client.post("/api/v1/directory/payments", json=mpesa_payload, headers=tenant_headers)
    assert successful.status_code == 201, successful.text
    assert successful.json()["status"] == "pending"
    assert successful.json()["provider"] == "daraja"

    another = client.post("/api/v1/directory/payments", json=mpesa_payload, headers=tenant_headers)
    assert another.status_code == 201, another.text
    monkeypatch.setattr(
        "app.main.daraja_stk_query",
        lambda checkout_id: {
            "CheckoutRequestID": checkout_id,
            "ResultCode": "0" if checkout_id == "checkout-success" else "1032",
        },
    )
    callback = {
        "Body": {
            "stkCallback": {
                "CheckoutRequestID": "checkout-success",
                "ResultCode": 0,
                "CallbackMetadata": {
                    "Item": [
                        {"Name": "Amount", "Value": 50000},
                        {"Name": "MpesaReceiptNumber", "Value": "QWE123456"},
                    ]
                },
            }
        }
    }
    callback_response = client.post("/api/v1/payments/daraja/callback", json=callback)
    assert callback_response.status_code == 200, callback_response.text
    completed_mpesa = next(
        row for row in client.get("/api/v1/directory/payments", headers=tenant_headers).json()
        if row["reference"] == "QWE123456"
    )
    assert completed_mpesa["status"] == "completed"

    callback["Body"]["stkCallback"]["CheckoutRequestID"] = "checkout-failed"
    failed_callback = client.post("/api/v1/payments/daraja/callback", json=callback)
    assert failed_callback.status_code == 200, failed_callback.text
    tenant_payments = client.get("/api/v1/directory/payments", headers=tenant_headers).json()
    assert any(row["provider"] == "daraja" and row["status"] == "failed" for row in tenant_payments)


def test_tenant_rent_account_requests_notices_and_notification_ownership(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    today = date.today()
    lease_start = today - timedelta(days=40)
    landlord = create_record(
        client,
        "landlords",
        {"name": "Portal Landlord", "email": "portal-landlord@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    agency = create_record(
        client,
        "agencies",
        {"name": "Portal Agency", "email": "portal-agency@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
        admin,
    )
    create_record(
        client,
        "agencies",
        {"name": "Other Portal Agency", "email": "other-portal-agency@example.co.ke", "phone": "0722345679", "password": "other-agency-pass-123"},
        admin,
    )
    prop = create_record(
        client,
        "properties",
        {"landlord_id": landlord["id"], "name": "Portal Court", "address": "Nairobi"},
        admin,
    )
    unit = create_record(
        client,
        "units",
        {"property_id": prop["id"], "unit_number": "B-02", "rent_amount": "30000.00"},
        admin,
    )
    create_record(
        client,
        "agreements",
        {"unit_id": unit["id"], "agency_id": agency["id"], "commission_rate": "8.00", "start_date": lease_start.isoformat()},
        admin,
    )
    tenant = create_record(
        client,
        "tenants",
        {"name": "Portal Tenant", "email": "portal-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    lease = create_record(
        client,
        "leases",
        {
            "tenant_id": tenant["id"],
            "unit_id": unit["id"],
            "start_date": lease_start.isoformat(),
            "monthly_rent": "30000.00",
        },
        admin,
    )
    tenant_token = sign_in(client, "portal-tenant@example.co.ke", "tenant-pass-123")
    tenant_headers = {"Authorization": f"Bearer {tenant_token}"}
    agency_token = sign_in(client, "portal-agency@example.co.ke", "agency-pass-123")
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    other_agency_token = sign_in(client, "other-portal-agency@example.co.ke", "other-agency-pass-123")
    other_agency_headers = {"Authorization": f"Bearer {other_agency_token}"}

    payment = create_record(
        client,
        "payments",
        {
            "lease_id": lease["id"],
            "amount": "5000.00",
            "paid_at": datetime.now(timezone.utc).isoformat(),
            "method": "cash",
        },
        agency_token,
    )
    assert payment["status"] == "completed"
    dashboard = client.get("/api/v1/dashboard", headers=tenant_headers)
    assert dashboard.status_code == 200
    account = dashboard.json()["tenant_rent_accounts"][0]
    assert account["rent_due_day"] == 1
    assert float(account["paid_to_date"]) == pytest.approx(5000)
    assert float(account["balance"]) == pytest.approx(float(account["charges_to_date"]) - 5000)

    pending = client.post(
        "/api/v1/directory/payments",
        json={"lease_id": lease["id"], "amount": "7000.00", "method": "cash"},
        headers=tenant_headers,
    )
    assert pending.status_code == 201, pending.text
    assert pending.json()["status"] == "pending"
    refreshed_account = client.get("/api/v1/dashboard", headers=tenant_headers).json()["tenant_rent_accounts"][0]
    assert float(refreshed_account["paid_to_date"]) == pytest.approx(5000)
    assert float(refreshed_account["balance"]) == pytest.approx(float(account["balance"]))

    updated_lease = client.patch(
        f"/api/v1/directory/leases/{lease['id']}",
        json={"rent_due_day": 20},
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert updated_lease.status_code == 200, updated_lease.text
    assert updated_lease.json()["rent_due_day"] == 20

    request = create_record(
        client,
        "tenant-requests",
        {
            "lease_id": lease["id"],
            "request_type": "maintenance",
            "subject": "Wi-Fi is not working",
            "description": "The connection keeps dropping in the apartment.",
        },
        tenant_token,
    )
    assert request["status"] == "submitted"
    assert [row["id"] for row in client.get(
        "/api/v1/directory/tenant-requests", headers=agency_headers
    ).json()] == [request["id"]]
    assert client.get(
        "/api/v1/directory/tenant-requests", headers=other_agency_headers
    ).json() == []
    assert client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={"status": "in_progress", "response": "A repair visit is being arranged."},
        headers=other_agency_headers,
    ).status_code == 403

    triaged = client.patch(
        f"/api/v1/tenant-requests/{request['id']}/maintenance-triage",
        json={
            "responsibility": "landlord",
            "estimated_cost": "4200.00",
            "response": "The agency recommends replacing the router.",
        },
        headers=agency_headers,
    )
    assert triaged.status_code == 200, triaged.text
    assert triaged.json()["owner_approval_status"] == "pending"
    assert float(triaged.json()["estimated_cost"]) == pytest.approx(4200)
    assert client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={"status": "in_progress", "response": "A repair visit is being arranged."},
        headers=agency_headers,
    ).status_code == 409

    landlord_token = sign_in(client, "portal-landlord@example.co.ke", "landlord-pass-123")
    landlord_headers = {"Authorization": f"Bearer {landlord_token}"}
    landlord_requests = client.get(
        "/api/v1/directory/tenant-requests", headers=landlord_headers
    )
    assert landlord_requests.status_code == 200
    assert request["id"] in {row["id"] for row in landlord_requests.json()}
    assert client.patch(
        f"/api/v1/tenant-requests/{request['id']}/owner-approval",
        json={"decision": "approve"},
        headers=tenant_headers,
    ).status_code == 403
    approved_estimate = client.patch(
        f"/api/v1/tenant-requests/{request['id']}/owner-approval",
        json={"decision": "approve"},
        headers=landlord_headers,
    )
    assert approved_estimate.status_code == 200, approved_estimate.text
    assert approved_estimate.json()["owner_approval_status"] == "approved"

    started = client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={"status": "in_progress", "response": "A repair visit is being arranged."},
        headers=agency_headers,
    )
    assert started.status_code == 200, started.text
    assert started.json()["response"] == "A repair visit is being arranged."
    missing_completion = client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={"status": "resolved", "response": "The tap has been repaired."},
        headers=agency_headers,
    )
    assert missing_completion.status_code == 422
    over_budget = client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={
            "status": "resolved",
            "actual_cost": "4500.00",
            "completion_notes": "Replaced the router.",
        },
        headers=agency_headers,
    )
    assert over_budget.status_code == 409
    revised_estimate = client.patch(
        f"/api/v1/tenant-requests/{request['id']}/maintenance-triage",
        json={
            "responsibility": "landlord",
            "estimated_cost": "4600.00",
            "response": "The contractor found an additional part was needed.",
        },
        headers=agency_headers,
    )
    assert revised_estimate.status_code == 200, revised_estimate.text
    assert revised_estimate.json()["status"] == "in_progress"
    assert revised_estimate.json()["owner_approval_status"] == "pending"
    reapproved_estimate = client.patch(
        f"/api/v1/tenant-requests/{request['id']}/owner-approval",
        json={"decision": "approve"},
        headers=landlord_headers,
    )
    assert reapproved_estimate.status_code == 200, reapproved_estimate.text
    resolved = client.patch(
        f"/api/v1/tenant-requests/{request['id']}",
        json={
            "status": "resolved",
            "contractor_name": "Northside Repairs",
            "contractor_phone": "0711223344",
            "scheduled_at": datetime.now(timezone.utc).isoformat(),
            "actual_cost": "4500.00",
            "completion_notes": "Replaced the router and tested the connection.",
            "response": "The Wi-Fi is working again.",
        },
        headers=agency_headers,
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["contractor_name"] == "Northside Repairs"
    assert float(resolved.json()["actual_cost"]) == pytest.approx(4500)
    assert resolved.json()["completion_notes"] == "Replaced the router and tested the connection."
    assert resolved.json()["resolved_at"]

    wifi_request = create_record(
        client,
        "tenant-requests",
        {
            "lease_id": lease["id"],
            "request_type": "maintenance",
            "subject": "Shared Wi-Fi outage",
            "description": "The building network is unavailable.",
        },
        tenant_token,
    )
    wifi_triage = client.patch(
        f"/api/v1/tenant-requests/{wifi_request['id']}/maintenance-triage",
        json={"responsibility": "shared", "estimated_cost": "1500.00"},
        headers=agency_headers,
    )
    assert wifi_triage.status_code == 200, wifi_triage.text
    assert wifi_triage.json()["owner_approval_status"] == "pending"
    assert client.patch(
        f"/api/v1/tenant-requests/{wifi_request['id']}/owner-approval",
        json={"decision": "decline"},
        headers=landlord_headers,
    ).status_code == 422
    declined_estimate = client.patch(
        f"/api/v1/tenant-requests/{wifi_request['id']}/owner-approval",
        json={"decision": "decline", "response": "Please obtain a quote from the ISP first."},
        headers=landlord_headers,
    )
    assert declined_estimate.status_code == 200, declined_estimate.text
    assert declined_estimate.json()["owner_approval_status"] == "declined"
    revised_triage = client.patch(
        f"/api/v1/tenant-requests/{wifi_request['id']}/maintenance-triage",
        json={
            "responsibility": "service_provider",
            "response": "The agency has opened a support ticket with the internet provider.",
        },
        headers=agency_headers,
    )
    assert revised_triage.status_code == 200, revised_triage.text
    assert revised_triage.json()["owner_approval_status"] == "not_required"
    assert client.patch(
        f"/api/v1/tenant-requests/{wifi_request['id']}",
        json={"status": "in_progress", "response": "The ISP is investigating the outage."},
        headers=agency_headers,
    ).status_code == 200

    renewal = create_record(
        client,
        "tenant-requests",
        {
            "lease_id": lease["id"],
            "request_type": "renewal",
            "subject": "Renew my lease",
            "description": "I would like to renew for another year.",
        },
        tenant_token,
    )
    accepted = client.patch(
        f"/api/v1/tenant-requests/{renewal['id']}",
        json={"status": "accepted", "response": "Renewal approved; we will prepare the agreement."},
        headers=agency_headers,
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert client.patch(
        f"/api/v1/tenant-requests/{renewal['id']}",
        json={"status": "declined"},
        headers=agency_headers,
    ).status_code == 422

    fallback_unit = create_record(
        client,
        "units",
        {"property_id": prop["id"], "unit_number": "B-03", "rent_amount": "30000.00"},
        admin,
    )
    fallback_lease = create_record(
        client,
        "leases",
        {
            "tenant_id": tenant["id"],
            "unit_id": fallback_unit["id"],
            "start_date": lease_start.isoformat(),
            "monthly_rent": "30000.00",
        },
        admin,
    )
    fallback_request = create_record(
        client,
        "tenant-requests",
        {
            "lease_id": fallback_lease["id"],
            "request_type": "maintenance",
            "subject": "Bedroom light not working",
            "description": "The ceiling light stopped working yesterday.",
        },
        tenant_token,
    )
    landlord_requests = client.get("/api/v1/directory/tenant-requests", headers=landlord_headers)
    assert landlord_requests.status_code == 200
    assert {row["id"] for row in landlord_requests.json()} >= {
        request["id"],
        fallback_request["id"],
    }
    direct_triage = client.patch(
        f"/api/v1/tenant-requests/{fallback_request['id']}/maintenance-triage",
        json={
            "responsibility": "landlord",
            "estimated_cost": "800.00",
            "response": "The landlord will arrange a replacement bulb.",
        },
        headers=landlord_headers,
    )
    assert direct_triage.status_code == 200, direct_triage.text
    assert direct_triage.json()["owner_approval_status"] == "approved"
    assert client.patch(
        f"/api/v1/tenant-requests/{fallback_request['id']}",
        json={"status": "in_progress", "response": "The replacement is arranged."},
        headers=landlord_headers,
    ).status_code == 200

    notice = create_record(
        client,
        "tenant-notices",
        {"lease_id": lease["id"], "title": "Water maintenance", "body": "Water will be unavailable on Friday morning."},
        agency_token,
    )
    tenant_notices = client.get("/api/v1/directory/tenant-notices", headers=tenant_headers)
    assert tenant_notices.status_code == 200
    assert [row["id"] for row in tenant_notices.json()] == [notice["id"]]
    notifications = client.get("/api/v1/notifications", headers=tenant_headers)
    assert notifications.status_code == 200
    assert {item["title"] for item in notifications.json()} >= {
        "Payment recorded",
        "Maintenance issue assessed",
        "Maintenance estimate approved",
        "Maintenance estimate declined",
        "Your rental request was updated",
        "New rental notice",
    }
    notification_id = notifications.json()[0]["id"]
    assert client.patch(
        f"/api/v1/notifications/{notification_id}/read", headers=agency_headers
    ).status_code == 404
    marked_read = client.patch(
        f"/api/v1/notifications/{notification_id}/read", headers=tenant_headers
    )
    assert marked_read.status_code == 200
    assert marked_read.json()["read_at"] is not None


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


def test_landlord_agency_agreement_requires_agency_and_landlord_approval(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    landlord_record = create_record(
        client,
        "landlords",
        {"name": "Agreement Landlord", "email": "agreement-landlord@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    agency_record = create_record(
        client,
        "agencies",
        {"name": "Agreement Agency", "email": "agreement-agency@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
        admin,
    )
    other_agency_record = create_record(
        client,
        "agencies",
        {"name": "Other Agency", "email": "other-agency@example.co.ke", "phone": "0722345679", "password": "agency-pass-456"},
        admin,
    )
    property_record = create_record(
        client,
        "properties",
        {"landlord_id": landlord_record["id"], "name": "Agreement Property", "address": "Nairobi"},
        admin,
    )
    unit = create_record(
        client,
        "units",
        {"property_id": property_record["id"], "unit_number": "A1", "rent_amount": "30000"},
        admin,
    )

    landlord_token = sign_in(client, "agreement-landlord@example.co.ke", "landlord-pass-123")
    agency_token = sign_in(client, "agreement-agency@example.co.ke", "agency-pass-123")
    other_agency_token = sign_in(client, "other-agency@example.co.ke", "agency-pass-456")
    landlord_headers = {"Authorization": f"Bearer {landlord_token}"}
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    other_agency_headers = {"Authorization": f"Bearer {other_agency_token}"}

    agency_directory = client.get("/api/v1/directory/agencies", headers=landlord_headers)
    assert agency_directory.status_code == 200
    assert {row["id"] for row in agency_directory.json()} == {
        agency_record["id"],
        other_agency_record["id"],
    }

    requested = client.post(
        "/api/v1/directory/agreements",
        json={
            "unit_id": unit["id"],
            "agency_id": agency_record["id"],
            "start_date": date.today().isoformat(),
        },
        headers=landlord_headers,
    )
    assert requested.status_code == 201, requested.text
    assert requested.json()["status"] == "pending_agency"
    assert requested.json()["commission_rate"] is None

    agreement_id = requested.json()["id"]
    wrong_agency_response = client.post(
        f"/api/v1/directory/agreements/{agreement_id}/agency-response",
        json={"decision": "accept", "commission_rate": 8},
        headers=other_agency_headers,
    )
    assert wrong_agency_response.status_code == 404

    proposed = client.post(
        f"/api/v1/directory/agreements/{agreement_id}/agency-response",
        json={"decision": "accept", "commission_rate": 8.5},
        headers=agency_headers,
    )
    assert proposed.status_code == 200, proposed.text
    assert proposed.json()["status"] == "pending_landlord"
    assert proposed.json()["commission_rate"] == pytest.approx(8.5)
    assert client.get("/api/v1/directory/properties", headers=agency_headers).json() == []

    approved = client.post(
        f"/api/v1/directory/agreements/{agreement_id}/landlord-approval",
        json={"decision": "approve"},
        headers=landlord_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"
    assert [row["id"] for row in client.get(
        "/api/v1/directory/properties", headers=agency_headers
    ).json()] == [property_record["id"]]

    tenant_record = create_record(
        client,
        "tenants",
        {"name": "Alex Tenant", "email": "alex-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    available_tenants = client.get(
        "/api/v1/directory/tenants", headers=agency_headers
    )
    assert available_tenants.status_code == 200
    assert [row["id"] for row in available_tenants.json()] == [tenant_record["id"]]

    lease_payload = {
        "tenant_id": tenant_record["id"],
        "unit_id": unit["id"],
        "start_date": date.today().isoformat(),
        "monthly_rent": "30000",
    }
    unauthorized_lease = client.post(
        "/api/v1/directory/leases",
        json=lease_payload,
        headers=other_agency_headers,
    )
    assert unauthorized_lease.status_code == 403

    lease = client.post(
        "/api/v1/directory/leases",
        json=lease_payload,
        headers=agency_headers,
    )
    assert lease.status_code == 201, lease.text
    assert lease.json()["tenant_name"] == "Alex Tenant"
    tenant_token = sign_in(
        client, "alex-tenant@example.co.ke", "tenant-pass-123"
    )
    tenant_units = client.get(
        "/api/v1/directory/units",
        headers={"Authorization": f"Bearer {tenant_token}"},
    )
    assert tenant_units.status_code == 200
    assert len(tenant_units.json()) == 1
    assert tenant_units.json()[0]["agency_name"] == "Agreement Agency"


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
    tenant_properties = client.get(
        "/api/v1/directory/properties", headers=tenant_headers
    ).json()
    assert [row["id"] for row in tenant_properties] == [property_two["id"]]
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


def test_frontend_development_origin_passes_private_network_cors_preflight(client: TestClient):
    response = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-private-network"] == "true"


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


def test_registration_rolls_back_when_otp_delivery_fails(client: TestClient, monkeypatch):
    registration = {
        "name": "OTP Delivery Failure",
        "email": "otp-delivery-failure@example.co.ke",
        "phone": "0712345678",
        "password": "Tenant88",
        "role": "tenant",
    }

    def fail_delivery(_email: str, _code: str):
        raise HTTPException(status_code=502, detail="Email delivery failed.")

    monkeypatch.setattr("app.main.send_email_otp", fail_delivery)
    failed = client.post("/api/v1/auth/register", json=registration)
    assert failed.status_code == 502

    monkeypatch.setattr("app.main.send_email_otp", lambda _email, _code: None)
    retried = client.post("/api/v1/auth/register", json=registration)
    assert retried.status_code == 201


def test_development_console_otp_skips_smtp(client: TestClient, monkeypatch, caplog):
    registration = {
        "name": "Console OTP Tenant",
        "email": "console-otp@example.co.ke",
        "phone": "0712345678",
        "password": "Tenant88",
        "role": "tenant",
    }
    monkeypatch.setattr("app.main.settings.app_env", "development")
    monkeypatch.setattr("app.main.settings.otp_log_to_console", True)

    def reject_smtp(_email: str, _code: str):
        raise AssertionError("SMTP should not be used when console OTP is enabled.")

    monkeypatch.setattr("app.main.send_email_otp", reject_smtp)
    response = client.post("/api/v1/auth/register", json=registration)

    assert response.status_code == 201
    assert "code" not in response.json()
    assert f"Development OTP for {registration['email']}:" in caplog.text


def test_console_otp_requires_development_environment(client: TestClient, monkeypatch, caplog):
    monkeypatch.setattr("app.main.settings.app_env", "production")
    monkeypatch.setattr("app.main.settings.otp_log_to_console", True)

    def reject_unconfigured_delivery():
        raise HTTPException(status_code=503, detail="Email OTP is not configured.")

    monkeypatch.setattr("app.main.ensure_email_delivery_configured", reject_unconfigured_delivery)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Production OTP Tenant",
            "email": "production-otp@example.co.ke",
            "phone": "0712345678",
            "password": "Tenant88",
            "role": "tenant",
        },
    )

    assert response.status_code == 503
    assert "Development OTP" not in caplog.text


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


def test_statements_inspections_reminders_and_admin_activity(client: TestClient):
    admin = sign_in(client, "admin@example.co.ke", "admin-password-123")
    today = date.today()
    landlord = create_record(
        client,
        "landlords",
        {"name": "Statement Owner", "email": "statement-owner@example.co.ke", "phone": "0712345678", "password": "landlord-pass-123"},
        admin,
    )
    create_record(
        client,
        "landlords",
        {"name": "Other Owner", "email": "other-owner@example.co.ke", "phone": "0712345679", "password": "other-landlord-pass-123"},
        admin,
    )
    agency = create_record(
        client,
        "agencies",
        {"name": "Statement Agency", "email": "statement-agency@example.co.ke", "phone": "0722345678", "password": "agency-pass-123"},
        admin,
    )
    prop = create_record(
        client,
        "properties",
        {"landlord_id": landlord["id"], "name": "Statement Court", "address": "Nairobi"},
        admin,
    )
    unit = create_record(
        client,
        "units",
        {"property_id": prop["id"], "unit_number": "C-01", "rent_amount": "20000.00"},
        admin,
    )
    lease_start = today - timedelta(days=60)
    lease_end = today + timedelta(days=30)
    create_record(
        client,
        "agreements",
        {
            "unit_id": unit["id"],
            "agency_id": agency["id"],
            "commission_rate": "5.00",
            "start_date": (today - timedelta(days=90)).isoformat(),
        },
        admin,
    )
    tenant = create_record(
        client,
        "tenants",
        {"name": "Statement Tenant", "email": "statement-tenant@example.co.ke", "phone": "0733345678", "password": "tenant-pass-123"},
        admin,
    )
    due_in_three_days = today + timedelta(days=3)
    lease = create_record(
        client,
        "leases",
        {
            "tenant_id": tenant["id"],
            "unit_id": unit["id"],
            "start_date": lease_start.isoformat(),
            "end_date": lease_end.isoformat(),
            "monthly_rent": "20000.00",
            "rent_due_day": due_in_three_days.day,
        },
        admin,
    )

    agency_token = sign_in(client, "statement-agency@example.co.ke", "agency-pass-123")
    landlord_token = sign_in(client, "statement-owner@example.co.ke", "landlord-pass-123")
    other_landlord_token = sign_in(client, "other-owner@example.co.ke", "other-landlord-pass-123")
    tenant_token = sign_in(client, "statement-tenant@example.co.ke", "tenant-pass-123")
    agency_headers = {"Authorization": f"Bearer {agency_token}"}
    landlord_headers = {"Authorization": f"Bearer {landlord_token}"}
    other_landlord_headers = {"Authorization": f"Bearer {other_landlord_token}"}
    tenant_headers = {"Authorization": f"Bearer {tenant_token}"}

    payment = create_record(
        client,
        "payments",
        {
            "lease_id": lease["id"],
            "amount": "100000.00",
            "paid_at": datetime.now(timezone.utc).isoformat(),
            "method": "cash",
        },
        agency_token,
    )
    statement = client.get(
        f"/api/v1/landlord-statements?year={today.year}&month={today.month}",
        headers=landlord_headers,
    )
    assert statement.status_code == 200, statement.text
    assert float(statement.json()["gross_collected"]) == pytest.approx(100000)
    assert float(statement.json()["landlord_income"]) == pytest.approx(95000)
    assert [row["id"] for row in statement.json()["payments"]] == [payment["id"]]
    other_statement = client.get(
        f"/api/v1/landlord-statements?year={today.year}&month={today.month}",
        headers=other_landlord_headers,
    )
    assert other_statement.status_code == 200
    assert other_statement.json()["payments"] == []

    inspection_data = {
        "lease_id": lease["id"],
        "inspection_type": "routine",
        "inspection_date": today.isoformat(),
        "kitchen_condition": "good",
        "plumbing_condition": "needs_repair",
        "notes": "Kitchen sink tap is leaking.",
    }
    landlord_inspection = create_record(
        client, "inspections", inspection_data, landlord_token
    )
    agency_inspection = create_record(
        client, "inspections", inspection_data, agency_token
    )
    assert landlord_inspection["created_by"] == "statement-owner@example.co.ke"
    assert agency_inspection["created_by"] == "statement-agency@example.co.ke"
    tenant_inspections = client.get(
        "/api/v1/directory/inspections", headers=tenant_headers
    )
    assert tenant_inspections.status_code == 200
    assert {row["id"] for row in tenant_inspections.json()} == {
        landlord_inspection["id"],
        agency_inspection["id"],
    }
    assert client.get(
        "/api/v1/directory/inspections", headers=other_landlord_headers
    ).json() == []
    assert client.post(
        "/api/v1/directory/inspections",
        json=inspection_data,
        headers=tenant_headers,
    ).status_code == 403

    notifications = client.get("/api/v1/notifications", headers=tenant_headers)
    assert notifications.status_code == 200
    reminder_items = [
        row for row in notifications.json()
        if row["resource_id"] == lease["id"]
        and row["title"] == "Rent due in 3 days"
    ]
    assert len(reminder_items) == 1
    repeated_notifications = client.get("/api/v1/notifications", headers=tenant_headers)
    assert len([
        row for row in repeated_notifications.json()
        if row["resource_id"] == lease["id"]
        and row["title"] == "Rent due in 3 days"
    ]) == 1
    assert any(
        row["resource_id"] == lease["id"]
        and row["title"] == "Lease expires in 30 days"
        for row in notifications.json()
    )

    admin_headers = {"Authorization": f"Bearer {admin}"}
    activities = client.get("/api/v1/directory/activity-logs", headers=admin_headers)
    assert activities.status_code == 200
    assert any(
        row["resource_type"] == "inspections"
        and row["actor_email"] == "statement-owner@example.co.ke"
        for row in activities.json()
    )
    assert client.get(
        "/api/v1/directory/activity-logs", headers=landlord_headers
    ).status_code == 403
