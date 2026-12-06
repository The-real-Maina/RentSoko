# RentSoko

RentSoko is a full-stack rental-management system for Kenya:

- **Frontend:** React, TypeScript, Vite.
- **Backend:** Python FastAPI REST API with JWT authentication and role-based access.
- **Database:** PostgreSQL for deployment, SQLAlchemy ORM, and Alembic migrations. SQLite is the local-development default.
- **Payments:** KES rent collection, tenant payment initiation, per-unit agency commission snapshots, landlord net amounts, and remittance tracking. M-Pesa STK Push is configurable through Daraja; bank transfer, cash, and other tenant submissions remain pending until the assigned agency confirms receipt.

An agency is appointed **per rental unit**, not per landlord. This supports one agency managing units for many landlords, and a landlord choosing different agencies for separate units. Each payment snapshots the agreement and commission that applied on its payment date.

## Run locally on Windows

Use Python 3.10+ and Node.js 20+. These steps use SQLite locally; Docker Compose below runs PostgreSQL.

1. Configure the API and its initial admin account:

   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```

   Edit `backend\.env`. Set a private `JWT_SECRET` and a strong `ADMIN_PASSWORD`. Local development enables terminal OTP output with `APP_ENV=development` and `OTP_LOG_TO_CONSOLE=true`; the code appears in the API terminal. This is for local testing only. To test email delivery instead, set `OTP_LOG_TO_CONSOLE=false` and use the example Mailpit SMTP settings, or configure a real SMTP account. Never use example credentials for real data.

2. Install and start the API (from the repository root):

   ```powershell
   py -m venv backend\.venv
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   Set-Location backend
   npm run dev
   ```

   The API runs at <http://127.0.0.1:8000>. Interactive API documentation is at <http://127.0.0.1:8000/docs>.

3. In a second terminal, start the React app (run this in `frontend`, not `backend`):

   ```powershell
   Set-Location frontend
   npm.cmd ci
   npm.cmd run dev
   ```

   Open <http://127.0.0.1:5173>. Sign in with the configured admin credentials, or select **Create an account** to register as a landlord, agency, or tenant. Admin accounts cannot be created through public registration.

The API's `FRONTEND_ORIGINS` setting already allows the Vite development address. Set `VITE_API_URL` in `frontend\.env.local` if the API runs at a different address; its default is `http://127.0.0.1:8000/api/v1`.

Landlords, agencies, and tenants use password-plus-email-OTP sign-in; system admins sign in with their password only. Public registration for landlords, agencies, and tenants also requires email verification. In local development, `APP_ENV=development` and `OTP_LOG_TO_CONSOLE=true` print OTPs to the API terminal without using SMTP. Never enable this setting in production: terminal and process logs expose usable verification codes. To test email instead, set `OTP_LOG_TO_CONSOLE=false`; Mailpit is available in Docker Compose at <http://localhost:8025>, or configure a real SMTP account. Codes expire after 10 minutes by default, allow five attempts, and are one-use; requests are limited to one code per minute. In production, OTP codes are not returned to the frontend or written to application logs. If SMTP is missing or unavailable, non-admin sign-in fails explicitly rather than issuing a session.

## Run the PostgreSQL stack with Docker Compose

Docker Desktop is required. First copy and edit `backend\.env` as above, then from the repository root:

```powershell
docker compose up --build
```

Open <http://localhost:8080>. Compose starts PostgreSQL and Mailpit, runs Alembic migrations, starts the API, and serves the React production build. With the local example settings, OTPs appear in the API output (`docker compose logs -f api`); set `OTP_LOG_TO_CONSOLE=false` to route them to Mailpit instead. The Compose database password is for local development only; change it and use managed secrets before deployment.

## Roles and main workflows

- **System admin:** platform-wide access to accounts and rental records for setup and support; payment access is limited to aggregate totals and status counts, not individual tenant records.
- **Landlord:** create, update, and delete their own properties and units; request agency management for individual units, review the agency's proposed commission, and approve or decline it; read their own agreements, leases, and payments, including landlord net amounts; view monthly statements and property inspections.
- **Agency:** read its own agreements, currently managed units/properties and active leases for those units; confirm a registered tenant's lease for its actively managed units; record rent, confirm tenant-submitted manual payments, and mark remittances only for its assigned units.
- **Tenant:** see their active home, lease, rent balance and next due date; initiate payments, print confirmed-payment receipts and a lease summary, report maintenance issues, request a renewal or move-out, read notices, and view inspections for their lease.

The API enforces these permissions independently of the frontend. Landlords can only create, update, or delete properties and units they own. Agencies may only create rent records for units covered by their management agreements and can confirm tenant submissions or mark their own eligible remittances. Tenants may initiate payment only for their own current lease on a unit with an active agency agreement. Bank transfer, cash, and other tenant submissions remain pending until the assigned agency confirms receipt. System administrators can see payment aggregates, but cannot access individual payment records or manage rent transactions. Every signed-in user can change their own password.

Rent due dates are configured per lease, default to the 1st of each month, and can be changed by an admin. The tenant balance includes completed payments only; pending payment claims do not reduce it. Maintenance and lease requests route to the active agency for the unit, or to the landlord when no agency is assigned. For maintenance, the assigned manager records whether the landlord, tenant, both, or a service provider is responsible, plus an estimate. For shared costs, the estimate is the landlord's share. If the landlord is expected to pay all or part, an agency must submit the estimate for the owner to approve before work can be marked in progress; the owner can decline with a reason so the agency can revise the plan. A landlord managing the request directly can authorize it without a separate approval step. Managers can add contractor and visit details to the work order; resolving it requires the final cost and completion notes, and landlord/shared costs cannot exceed the approved estimate. Wi-Fi responsibility depends on the lease and whether the service is landlord-provided, shared, or the tenant's own subscription. RentSoko records coordination and approval, but does not charge tenants or pay contractors.

Landlords can view and print a monthly statement with completed rent, agency commission, landlord income and resolved landlord/shared maintenance expenses. Rent and lease-expiry reminders are in-app only: RentSoko generates them when a user opens or refreshes notifications, and deduplicates each reminder for its event. This MVP does not send email/SMS reminders or run a background scheduler. Property inspections provide move-in, routine and move-out condition checklists without photo uploads. The admin activity log records account and rental record changes, payment confirmations/remittances, maintenance triage and approvals, and verified M-Pesa outcomes; it is available only to system administrators. Agencies and landlords can post notices for a current lease. Tenants receive in-app notifications for request updates, notices, and payment confirmations. Receipts, lease summaries and landlord statements can be printed or saved as PDF from the browser.

When updating an existing local database, run the Alembic migrations from `backend\` before starting the API:

```powershell
python -m alembic upgrade head
```

Landlords, agencies, and tenants can register from the sign-in page. A landlord creates a property and its units, then requests management from an agency for each unit. The agency accepts with a proposed commission or declines; the landlord approves or declines the proposed commission. Only an approved agreement gives the agency access to that unit. An agency can then select a registered tenant who has no active lease and confirm their lease on an actively managed unit; the tenant's portal will show the unit and assigned agency. Admins can also set up properties, direct active agreements, and leases. Admin sign-in is bootstrapped only from `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend\.env`.

Create records in this order: landlord and agency accounts → landlord property and units → per-unit agency request, agency commission proposal, and landlord approval → tenant account → agency confirms the tenant's lease → tenant initiates rent payment. The API calculates the commission from the active management agreement, using decimal currency values. The agency must confirm bank-transfer, cash, and other submissions; M-Pesa payments are marked complete only after the callback is checked against Daraja's transaction status.

API resources are under `/api/v1`; the OpenAPI schema and complete endpoint list are available from `/docs`.

To run the API tests, install `backend\requirements-dev.txt` in the same virtual environment and run `pytest` from `backend\`.

## M-Pesa Daraja sandbox

The tenant payment page supports an M-Pesa STK Push and manual bank-transfer, cash, or other payment submissions. To enable STK Push, configure `DARAJA_CONSUMER_KEY`, `DARAJA_CONSUMER_SECRET`, `DARAJA_SHORTCODE`, `DARAJA_PASSKEY`, and `DARAJA_CALLBACK_URL` in the backend environment. The default `DARAJA_ENVIRONMENT=sandbox` keeps requests on Safaricom's sandbox API. The callback URL must be a publicly reachable HTTPS URL pointing to `/api/v1/payments/daraja/callback`; local development needs an HTTPS tunnel. Obtain sandbox credentials from Safaricom's Daraja developer portal. Never put credentials in the frontend or commit them.

Without those values, tenants can still submit bank-transfer, cash, or other payment claims, but the M-Pesa option returns a clear configuration error. STK Push accepts whole-KES amounts only. Daraja callbacks are checked against the provider's STK query endpoint before a payment is marked complete; a browser response is never treated as proof of payment.

## Project layout

```text
backend/
  app/                 FastAPI endpoints, authorization, SQLAlchemy models
  migrations/          Alembic schema history
frontend/
  src/                 React/TypeScript application
compose.yaml           PostgreSQL + API + frontend local stack
```
