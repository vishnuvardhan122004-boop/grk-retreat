"""WhatsApp alerts through the Meta WhatsApp Cloud API.

Off unless WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ALERT_NUMBERS are set.
A failure here is only logged: it must never block or break a booking.
"""
import logging
import re
import threading

import requests
from django.conf import settings
from django.db import transaction

log = logging.getLogger(__name__)


def _clean(value) -> str:
    """Template parameters may not contain newlines, tabs or long runs of spaces, and may not be empty."""
    text = re.sub(r"\s+", " ", str(value if value is not None else "")).strip()
    return text[:200] or "-"


def _numbers() -> list[str]:
    out = []
    for n in settings.WHATSAPP_ALERT_NUMBERS:
        digits = re.sub(r"\D", "", n)
        if len(digits) == 10:  # bare Indian mobile number: add the country code
            digits = "91" + digits
        if digits:
            out.append(digits)
    return out


def enabled() -> bool:
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID and _numbers())


def send_template(to: str, template: str, params: list) -> bool:
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": _clean(p)} for p in params]}],
        },
    }
    try:
        r = requests.post(url, json=payload, timeout=10,
                          headers={"Authorization": f"Bearer {settings.WHATSAPP_TOKEN}"})
    except requests.RequestException as e:
        log.warning("WhatsApp send to %s failed: %s", to[-4:], e)
        return False
    if r.status_code >= 300:
        log.warning("WhatsApp send to ...%s failed (%s): %s", to[-4:], r.status_code, r.text[:500])
        return False
    return True


def payment_alert_params(booking) -> list:
    """Order must match the {{1}}..{{5}} placeholders in the approved template."""
    return [
        booking.customer_name,
        f"{booking.total:.0f}" if booking.total == int(booking.total) else f"{booking.total:.2f}",
        booking.reference,
        booking.customer_phone,
        booking.upi_utr or "not given",
    ]


def notify_payment_claimed(booking) -> None:
    """Tell the admin number(s) that a guest tapped "I have paid". Sent after the database commit, off the request thread."""
    if not enabled():
        return
    params = payment_alert_params(booking)
    numbers = _numbers()
    template = settings.WHATSAPP_ALERT_TEMPLATE

    def send():
        for n in numbers:
            send_template(n, template, params)

    def start():
        if settings.WHATSAPP_SYNC:  # tests
            send()
        else:
            threading.Thread(target=send, daemon=True).start()

    transaction.on_commit(start)
