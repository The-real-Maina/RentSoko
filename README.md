# RentSoko

RentSoko is a full-stack rental-management system for Kenya:

- **Frontend:** React, TypeScript, Vite.
- **Backend:** Python FastAPI REST API with JWT authentication and role-based access.
- **Database:** PostgreSQL for deployment, SQLAlchemy ORM, and Alembic migrations. SQLite is the local-development default.
- **Payments:** KES rent collection, per-unit agency commission snapshots, landlord net amounts, and remittance tracking. Payment records include provider, status, receipt/reference, and Daraja request/callback fields for a future M-Pesa Daraja integration.

An agency is appointed **per rental unit**, not per landlord. This supports one agency managing units for many landlords, and a landlord choosing different agencies for separate units. Each payment snapshots the agreement and commission that applied on its payment date.

## Run locally on Windows

Use Python 3.10+ and Node.js 20+. These steps use SQLite locally; Docker Compose below runs PostgreSQL.

1. Configure the API and its initial admin account:

   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```

   Edit `backend\.env`. Set a private `JWT_SECRET`, a strong `ADMIN_PASSWORD`, and your SMTP settings before starting. Email is required for OTP sign-in; use an SMTP account authorized to send from `SMTP_FROM_EMAIL`. Never use example credentials for real data.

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

Landlords, agencies, and tenants use password-plus-email-OTP sign-in; system admins sign in with their password only. Public registration for landlords, agencies, and tenants also requires email verification. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM_EMAIL`, and `SMTP_STARTTLS` in `backend\.env`; set `SMTP_USERNAME` and `SMTP_PASSWORD` if your provider requires authentication. Codes expire after 10 minutes by default, allow five attempts, and are one-use; requests are limited to one code per minute. No OTP code is returned to the frontend or written to application logs. If SMTP is missing or unavailable, non-admin sign-in fails explicitly rather than issuing a session.

## Run the PostgreSQL stack with Docker Compose

Docker Desktop is required. First copy and edit `backend\.env` as above, then from the repository root:

```powershell
docker compose up --build
```

Open <http://localhost:8080>. Compose starts PostgreSQL, runs Alembic migrations, starts the API, and serves the React production build. The Compose database password is for local development only; change it and use managed secrets before deployment.

## Roles and main workflows

- **System admin:** platform-wide access to accounts and rental records for setup and support; payment access is limited to aggregate totals and status counts, not individual tenant records.
- **Landlord:** create, update, and delete their own properties and units; read their own agreements, leases, and payments, including landlord net amounts.
- **Agency:** read its own agreements, currently managed units/properties and active leases for those units, plus payments collected during its agreements; record rent and mark remittances only for its assigned units.
- **Tenant:** read only their own profile, leased units, leases, and payment history.

The API enforces these permissions independently of the frontend. Landlords can only create, update, or delete properties and units they own. Agencies may only create rent records for units covered by their management agreements and can mark their own eligible remittances. Tenants have read-only access to their own rental records. System administrators can see payment aggregates, but cannot access individual payment records or manage rent transactions. Every signed-in user can change their own password.

Landlords, agencies, and tenants can register from the sign-in page. The admin still needs to add or connect their properties, agency agreements, and leases before those accounts can access portfolio records. Admin sign-in is bootstrapped only from `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend\.env`.

Create records in this order: landlord and agency → property and units → per-unit agency agreement → tenant and lease → rent payment. For payments, the API calculates the commission from the management agreement active on the payment date, using decimal currency values.

API resources are under `/api/v1`; the OpenAPI schema and complete endpoint list are available from `/docs`.

To run the API tests, install `backend\requirements-dev.txt` in the same virtual environment and run `pytest` from `backend\`.

## M-Pesa Daraja integration boundary

Daraja is **not connected yet**. Current payment entry records a rent payment that has already been received. The database is prepared to store a pending/completed/failed/reversed status, provider, payer phone, M-Pesa receipt reference, merchant/checkout request IDs, and callback payload. Add Daraja credentials only on the backend, then implement a provider adapter and an authenticated/idempotent callback workflow; do not mark a payment as completed based solely on a browser redirect.

## Project layout

```text
backend/
  app/                 FastAPI endpoints, authorization, SQLAlchemy models
  migrations/          Alembic schema history
frontend/
  src/                 React/TypeScript application
compose.yaml           PostgreSQL + API + frontend local stack
```
