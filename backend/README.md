# GRK Retreat backend (Django REST + PostgreSQL + Razorpay)

## Local setup
```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # set DJANGO_DEBUG=True for local dev; SQLite is used if DATABASE_URL is unset
python manage.py migrate
python manage.py seed_grk          # creates the GRK Retreat event with PLACEHOLDER content
python manage.py createsuperuser
python manage.py runserver
```
Swagger UI: `/api/docs/` · OpenAPI schema: `/api/schema/`

## Admin console (`/admin/`)
Log in with the superuser. Open **Events → GRK Retreat** to edit everything on one page:
event details, **hero carousel / about / gallery images** (upload, set placement and order, hide),
ticket types (price, inventory, per-booking limits, sale window), programme, inclusions, rules, FAQs,
tax/fee percentages, legal text and publish/unpublish. **Bookings** shows payments, tickets 
bookings; **Audit logs** shows security-relevant actions.

## Frontend API (base `/api/v1/`)
| Method | Path | Purpose |
|---|---|---|
| GET | `event/` | Published event with images, programme, tickets and live availability |
| POST | `bookings/` | Create booking + Razorpay order. Body: `ticket_type, quantity, name, phone, email, accept_terms`. Optional `Idempotency-Key` header. Returns `reference, access_token, amount, razorpay{key_id, order_id, amount_paise}` |
| POST | `bookings/{ref}/verify-payment/` | Body: `access_token, razorpay_order_id, razorpay_payment_id, razorpay_signature`. Signature checked server-side |
| GET | `bookings/{ref}/?token=` | Status + tickets (tickets only when paid) |
| GET | `tickets/{id}/qr.png?token=[&download=1]` | QR image |
| POST | `payments/razorpay/webhook/` | Razorpay webhook (HMAC verified, idempotent by event id) |
| POST | `auth/token/` | Staff login → token (`Authorization: Token …`) |
| POST | `checkin/` | Staff only. Body `{code}` (QR contents) |
| GET | `admin-api/dashboard/`, `admin-api/bookings.csv` | Staff only |

Example create response:
```json
{"reference":"GRK-1A2B3C4D","access_token":"…","amount":"699.00","currency":"INR",
 "expires_at":"2026-12-30T10:15:00Z",
 "razorpay":{"key_id":"rzp_live_…","order_id":"order_…","amount_paise":69900}}
```
Errors: `{"error":{"code":"sold_out","message":"…"}}`. The success page must come from
`verify-payment` / `GET bookings/{ref}` returning `status: "paid"`, never from the Razorpay checkout callback alone.

## Payments & inventory
- Prices are computed on the server (ticket price + event tax % + fee %). Client totals are display-only.
- Unpaid bookings hold stock for `BOOKING_HOLD_MINUTES`; run `python manage.py expire_bookings` every minute (cron).
  Lapsed holds stop counting immediately even before the command runs.
- Payment arriving after the hold expired still issues tickets (money was taken).
- Counter (offline) sales: `/counter` page, cash or UPI recorded per sale, separate counter stock set per ticket type in the console. Counter accounts are created in the console Team tab (max 3 admin accounts).
- Configure the Razorpay webhook to `https://<api>/api/v1/payments/razorpay/webhook/` with events
  `payment.captured`, `payment.failed`, `order.paid`, and put its secret in `RAZORPAY_WEBHOOK_SECRET`.

## Deployment
1. Provision PostgreSQL; set env vars from `.env.example` (never commit real secrets).
2. `docker build` (Dockerfile runs collectstatic, migrations and gunicorn) or run
   `gunicorn config.wsgi` behind HTTPS (nginx/Railway/Render).
3. Persist `MEDIA_ROOT` (volume or object storage) - admin-uploaded images live there. In production serve
   `/media/` from nginx/CDN (Django only serves it in DEBUG).
4. `python manage.py migrate && python manage.py seed_grk && python manage.py createsuperuser`.
5. Schedule `expire_bookings` each minute.
6. Run tests: `DJANGO_DEBUG=1 python manage.py test`.

## Status
28 automated tests (bookings, pricing, inventory, payments/webhooks, auth, QR check-in). Tested on SQLite only so far;
run the suite against PostgreSQL and do a Razorpay test-mode end-to-end before launch. Not yet declared production-ready.

## Railway + Vercel (current setup)
- Railway service `api` (root `/backend`, Dockerfile) + Postgres + volume at `/data` for uploaded images.
- Set `DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, `DJANGO_SUPERUSER_PASSWORD` in Railway variables to create the admin login on deploy (ignored if it already exists).
- Optional: set `DJANGO_ADMIN_URL` (e.g. `ops-9f3k2/`) to move the Django admin login off the guessable `/admin/`. The login form is also limited to 10 attempts per IP per 15 minutes.
- Vercel: import the repo, Root Directory `frontend`, env `VITE_API_BASE_URL=https://<railway-domain>`. Then add the Vercel URL to `CORS_ALLOWED_ORIGINS` on Railway.

## Gate staff & admin console (frontend routes)
- `/staff` - gate scanner. Staff sign in, scan the booking QR with the phone camera, see guest count / already-in / left, and mark N guests arrived. One QR covers the whole booking; a booking can never admit more guests than it paid for.
- `/console` - admin console (superusers only): revenue, inventory, bookings search, full activity log, CSV export.
- Create gate accounts in Django admin → Users with "Staff status" ticked and NOT superuser: they can check in guests but cannot see customer data or revenue.

## Returning customers
- The ticket page has Download (PNG pass with serials + QR), Share (native share sheet/WhatsApp) and Copy link.
- Bookings are remembered on the device ("My tickets"), and `/my-tickets` also finds them by mobile number + email (both must match; rate limited).
- Optional email of the permanent ticket link: set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` and `FRONTEND_URL` on the API. Without `EMAIL_HOST` nothing is sent.

## Guest accounts (Google sign-in + SMS verification)
Guests sign in with Google, verify their mobile with a 6-digit SMS code, then pay. The server takes the booking
phone/email from the verified account (never from the request body). Login is enforced only when BOTH
`GOOGLE_CLIENT_ID` and `FAST2SMS_API_KEY` are set (override with `REQUIRE_CUSTOMER_LOGIN`).

| Variable (Railway, service `api`) | Value |
|---|---|
| `GOOGLE_CLIENT_ID` | (turns on Google login by itself) OAuth Web client id (`...apps.googleusercontent.com`). Not secret. |
| `FAST2SMS_API_KEY` | Fast2SMS dev API key (secret). |
| `FAST2SMS_ROUTE` | `q` (Quick SMS, no DLT, default) or `dlt` (approved template). |
| `FAST2SMS_SENDER_ID`, `FAST2SMS_MESSAGE_ID` | Only for `dlt`: your approved sender id and template message id (one `{#var#}` for the code). |

Endpoints: `GET auth/config/`, `POST auth/google/`, `GET|PATCH auth/me/`, `POST auth/phone/send/`, `POST auth/phone/verify/`,
`GET me/bookings/` (customer session: `Authorization: Bearer <session>`; staff keep `Token`). Codes expire in 5 min, 5 attempts,
30 s resend gap, 3 per phone per hour, 6 per account per day (protects the SMS budget).
