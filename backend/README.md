# GRK Retreat backend (Django REST + PostgreSQL, UPI payments)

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
| POST | `bookings/` | Create a pending booking; guest pays by UPI, organiser confirms in /console. Body: `ticket_type, quantity, name, phone, email, accept_terms`. Optional `Idempotency-Key` header. Returns `reference, access_token, amount, upi{upi_id, link, qr_url}` |
| GET | `bookings/{ref}/?token=` | Status + tickets (tickets only when paid) |
| GET | `tickets/{id}/qr.png?token=[&download=1]` | QR image |
| POST | `auth/token/` | Staff login → token (`Authorization: Token …`) |
| POST | `checkin/` | Staff only. Body `{code}` (QR contents) |
| GET | `admin-api/dashboard/`, `admin-api/bookings.csv` | Staff only |

Example create response:
```json
{"reference":"GRK-1A2B3C4D","access_token":"…","amount":"699.00","currency":"INR",
 "expires_at":"2026-12-30T10:15:00Z",

```
Errors: `{"error":{"code":"sold_out","message":"…"}}`. The success page must come from
the organiser pressing Confirm in /console; a guest tapping "I have paid" never issues tickets.

## Payments & inventory
- Prices are computed on the server (ticket price + event tax % + fee %). Client totals are display-only.
- Unpaid bookings hold stock for `BOOKING_HOLD_MINUTES`; run `python manage.py expire_bookings` every minute (cron).
  Lapsed holds stop counting immediately even before the command runs.
- Payment arriving after the hold expired still issues tickets (money was taken).
- Counter (offline) sales: `/counter` page, cash or UPI recorded per sale, separate counter stock set per ticket type in the console. Counter accounts are created in the console Team tab (max 3 admin accounts).
- Set `UPI_ID` and `UPI_PAYEE_NAME` (or the event UPI fields in admin).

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
run the suite against PostgreSQL and do a UPI end-to-end before launch. Not yet declared production-ready.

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

## Guest accounts (mobile number + password)
Guests must register (name, mobile, email, password) and log in before booking. The server takes the booking
name/phone/email from the account, never from the request body. Passwords are stored as salted hashes (never readable),
min 8 chars and not only digits. Login is rate limited (10/min per IP) and an account locks for 15 min after 5 wrong passwords.
Changing a password signs out every other device.

Forgot password: no SMS/email service is used. In `/console` -> Guests, search the guest and press "Reset password";
a one-time temporary password is shown to the admin, who passes it on. The guest must set their own after logging in.

Endpoints: `POST auth/register/`, `POST auth/login/`, `GET auth/me/`, `POST auth/password/`, `GET me/bookings/`
(customer session: `Authorization: Bearer <session>`; staff keep `Token`), admin: `GET admin-api/customers/?q=`,
`POST admin-api/customers/<id>/reset-password/`. Google/SMS settings are gone; no new env vars are needed.

## WhatsApp payment alert (optional)

When a guest taps "I have paid", the backend sends an approved WhatsApp template to the admin number(s) through the Meta WhatsApp Cloud API. It stays off until these Railway variables are set:

| Variable | Example | Notes |
|---|---|---|
| `WHATSAPP_TOKEN` | (secret) | Permanent system-user token |
| `WHATSAPP_PHONE_NUMBER_ID` | `1239349842587448` | From WhatsApp > API Setup |
| `WHATSAPP_ALERT_NUMBERS` | `919008655227` | Comma separated, country code included |
| `WHATSAPP_ALERT_TEMPLATE` | `grk_payment_alert` | Default shown |
| `WHATSAPP_TEMPLATE_LANG` | `en` | Must match the template's language code exactly |

Template body placeholders, in order: `{{1}}` guest name, `{{2}}` amount (₹), `{{3}}` booking reference, `{{4}}` guest mobile, `{{5}}` UTR (or "not given"). A failed send is only logged and never blocks a booking.

### Guest QR ticket on WhatsApp (optional)

When an admin presses Confirm, the guest's mobile gets the `WHATSAPP_TICKET_TEMPLATE` template (e.g. `grk_ticket`, off when empty). Header: image (the booking's QR, fetched by Meta from `PUBLIC_API_URL`). Body placeholders: `{{1}}` guest name, `{{2}}` booking reference, `{{3}}` ticket numbers, `{{4}}` ticket link. The QR still shows on the website as before.
