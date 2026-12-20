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
        digits = _normalise(n)  # a bare 10-digit Indian number gets the 91 country code
        if digits:
            out.append(digits)
    return out


def _normalise(n: str) -> str:
    digits = re.sub(r"\D", "", n or "")
    return "91" + digits if len(digits) == 10 else digits


def configured() -> bool:
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)


def enabled() -> bool:
    return bool(configured() and _numbers())


def send_template(to: str, template: str, params: list, header_image: str | None = None) -> bool:
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    components = []
    if header_image:
        components.append({"type": "header", "parameters": [{"type": "image", "image": {"link": header_image}}]})
    components.append({"type": "body", "parameters": [{"type": "text", "text": _clean(p)} for p in params]})
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": components,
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

    _send_after_commit(numbers, template, params)


def _send_after_commit(numbers, template, params, header_image=None):
    def send():
        for n in numbers:
            send_template(n, template, params, header_image)

    def start():
        if settings.WHATSAPP_SYNC:  # tests
            send()
        else:
            threading.Thread(target=send, daemon=True).start()

    transaction.on_commit(start)


def ticket_params(booking) -> list:
    """Order must match {{1}}..{{4}} in the guest ticket template."""
    from .services import serial_range

    link = f"{settings.FRONTEND_URL}/booking/{booking.reference}?token={booking.access_token}"
    return [booking.customer_name, booking.reference, serial_range(list(booking.tickets.all())), link]


def send_guest_ticket(booking) -> None:
    """After an admin confirms, send the guest their QR ticket (image header) on WhatsApp. Off unless WHATSAPP_TICKET_TEMPLATE is set."""
    to = _normalise(booking.customer_phone)
    if not (configured() and settings.WHATSAPP_TICKET_TEMPLATE and to):
        return
    image = f"{settings.PUBLIC_API_URL}/api/v1/bookings/{booking.reference}/qr.png?token={booking.access_token}"
    _send_after_commit([to], settings.WHATSAPP_TICKET_TEMPLATE, ticket_params(booking), header_image=image)
