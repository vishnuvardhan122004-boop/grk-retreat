"""Thin Razorpay wrapper so tests can replace it. Secrets come only from settings/env."""
import hashlib
import hmac

import razorpay
from django.conf import settings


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
