# GRK Retreat - party booking website

- `backend/` Django REST + PostgreSQL + Razorpay (admin console at `/admin/`, Swagger at `/api/docs/`). See `backend/README.md`.
- `frontend/` React + Vite + Tailwind. `cd frontend && npm i && npm run dev` (proxies `/api` to `localhost:8000`;
  set `VITE_API_BASE_URL` for production builds). With no backend running, dev mode shows labelled mock data.

Event: GRK Retreat, 31 Dec 2026, ₹699. Unconfirmed details (event name, times, address, contact, socials, legal text,
tax/fees, ticket inventory, Razorpay keys) are PLACEHOLDERS editable from the Django admin / env vars.
