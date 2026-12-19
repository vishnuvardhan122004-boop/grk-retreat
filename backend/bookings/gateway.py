"""Thin Razorpay wrapper so tests can replace it. Secrets come only from settings/env."""
import hashlib
import hmac

import razorpay
from django.conf import settings


class GatewayError(Exception):
    """A payment provider refused the request; the message is safe to show to the organiser."""


def _client():
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def create_order(amount_paise: int, receipt: str) -> dict:
    return _client().order.create(
        {"amount": amount_paise, "currency": "INR", "receipt": receipt, "payment_capture": 1}
    )


def verify_payment_signature(order_id: str, payment_id: str, signature: str) -> bool:
    expected = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
    ).hexdigest()
    return bool(settings.RAZORPAY_KEY_SECRET) and hmac.compare_digest(expected, signature or "")


def verify_webhook_signature(body: bytes, signature: str) -> bool:
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    if not secret:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def order_payments(order_id: str) -> list:
    return _client().order.payments(order_id).get("items", [])


def create_payment_link(amount_paise: int, reference: str, description: str, callback_url: str,
                        name: str = "", email: str = "", contact: str = "") -> dict:
    customer = {k: v for k, v in {"name": name, "email": email, "contact": contact}.items() if v}
    data = {
        "amount": amount_paise, "currency": "INR", "accept_partial": False, "reference_id": reference,
        "description": description, "customer": customer, "notify": {"sms": False, "email": False},
        "reminder_enable": False, "callback_url": callback_url, "callback_method": "get",
    }
    return _client().payment_link.create(data)


def fetch_payment_link(link_id: str) -> dict:
    return _client().payment_link.fetch(link_id)


# ---- Cashfree (hosted checkout). Order ids we send are "cf_<booking reference>". ----
def _cf_base() -> str:
    return "https://api.cashfree.com/pg" if settings.CASHFREE_ENV == "production" else "https://sandbox.cashfree.com/pg"


def _cf_headers() -> dict:
    return {"x-client-id": settings.CASHFREE_APP_ID, "x-client-secret": settings.CASHFREE_SECRET_KEY,
            "x-api-version": "2023-08-01", "Content-Type": "application/json"}


def cashfree_create_order(order_id: str, amount_paise: int, customer_id: str, name: str, email: str,
                          phone: str, return_url: str, notify_url: str) -> dict:
    import requests

    details = {"customer_id": customer_id, "customer_phone": phone, "customer_name": name}
    if email:
        details["customer_email"] = email
    body = {"order_id": order_id, "order_amount": amount_paise / 100, "order_currency": "INR",
            "customer_details": details, "order_meta": {"return_url": return_url, "notify_url": notify_url}}
    r = requests.post(f"{_cf_base()}/orders", json=body, headers=_cf_headers(), timeout=15)
    if not r.ok:
        try:
            msg = r.json().get("message") or r.text[:200]
        except ValueError:
            msg = r.text[:200]
        raise GatewayError(f"Cashfree {r.status_code}: {msg}")
    return r.json()


def cashfree_fetch_order(order_id: str) -> dict:
    import requests

    r = requests.get(f"{_cf_base()}/orders/{order_id}", headers=_cf_headers(), timeout=15)
    r.raise_for_status()
    return r.json()


def cashfree_order_payments(order_id: str) -> list:
    import requests

    r = requests.get(f"{_cf_base()}/orders/{order_id}/payments", headers=_cf_headers(), timeout=15)
    r.raise_for_status()
    return r.json()


def verify_cashfree_webhook(body: bytes, signature: str, timestamp: str) -> bool:
    import base64

    if not settings.CASHFREE_SECRET_KEY or not signature or not timestamp:
        return False
    digest = hmac.new(settings.CASHFREE_SECRET_KEY.encode(), timestamp.encode() + body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature)
