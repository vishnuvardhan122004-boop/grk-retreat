"""SMS sending. Fast2SMS in production; keys come from environment variables only."""
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)
API = "https://www.fast2sms.com/dev/bulkV2"


class SMSError(Exception):
    pass


def send_otp_sms(phone10: str, code: str) -> None:
    """phone10 = 10-digit Indian mobile number."""
    if settings.SMS_BACKEND == "console":  # local development only
        log.warning("DEV OTP for %s: %s", phone10, code)
        return
    if not settings.FAST2SMS_API_KEY:
        raise SMSError("SMS is not configured.")
    headers = {"authorization": settings.FAST2SMS_API_KEY, "Content-Type": "application/json"}
    if settings.FAST2SMS_ROUTE == "dlt":
        # DLT route: approved template; FAST2SMS_MESSAGE_ID is the template's message id in the panel,
        # and the template has one variable ({#var#}) that receives the code.
        body = {"route": "dlt", "sender_id": settings.FAST2SMS_SENDER_ID, "message": settings.FAST2SMS_MESSAGE_ID,
                "variables_values": code, "numbers": phone10, "flash": 0}
    else:
        # Quick SMS route (no DLT). Costs more per SMS; needs "Quick API Access" enabled and a ₹100+ recharge.
        body = {"route": "q", "message": f"{code} is your GRK Retreat verification code. Valid for 5 minutes.",
                "numbers": phone10, "flash": 0}
    try:
        r = requests.post(API, json=body, headers=headers, timeout=10)
        data = r.json()
    except Exception as exc:  # noqa: BLE001
        raise SMSError("SMS provider unreachable.") from exc
    if not data.get("return"):
        log.error("Fast2SMS rejected request: %s", data.get("message"))
        raise SMSError("SMS provider rejected the request.")
