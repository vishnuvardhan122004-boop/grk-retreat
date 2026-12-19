import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.utils import timezone

from bookings.models import AuditLog

from . import sms
from .models import Customer, PhoneOTP

SESSION_SALT = "grk-customer-session"
SESSION_MAX_AGE = 30 * 24 * 3600
OTP_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 5
RESEND_GAP = timedelta(seconds=30)
MAX_PER_PHONE_HOUR = 3
MAX_PER_CUSTOMER_DAY = 6


class AccountError(Exception):
    def __init__(self, message, code="account_error", http=400):
        super().__init__(message)
        self.message, self.code, self.http = message, code, http


def normalize_phone(raw: str) -> str:
    """Accepts 9876543210, +919876543210, 09876543210 ... returns 10 digits or raises."""
    digits = "".join(c for c in (raw or "") if c.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise AccountError("Enter a valid 10-digit Indian mobile number.", "invalid_phone")
    return digits


def verify_google_credential(credential: str) -> dict:
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    if not settings.GOOGLE_CLIENT_ID:
        raise AccountError("Google sign-in is not configured.", "not_configured", 503)
    try:
        info = id_token.verify_oauth2_token(credential, g_requests.Request(), settings.GOOGLE_CLIENT_ID)
    except Exception as exc:  # noqa: BLE001 - bad signature, wrong audience, expired ...
        raise AccountError("Google sign-in failed. Please try again.", "invalid_credential", 401) from exc
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com") or not info.get("email_verified"):
        raise AccountError("Your Google email is not verified.", "email_unverified", 401)
    return info


def login_with_google(credential: str, ip=None) -> Customer:
    info = verify_google_credential(credential)
    cust, _ = Customer.objects.update_or_create(
        google_sub=info["sub"],
        defaults={"email": info["email"].lower(), "picture": info.get("picture", "")[:500],
                  "last_login_at": timezone.now()},
    )
    if not cust.name:
        cust.name = (info.get("name") or "")[:120]
        cust.save(update_fields=["name"])
    AuditLog.log("customer.login", actor=cust.email, ip=ip)
    return cust


def issue_session(cust: Customer) -> str:
    return signing.dumps({"c": cust.pk}, salt=SESSION_SALT)


def customer_from_session(token: str):
    try:
        data = signing.loads(token, salt=SESSION_SALT, max_age=SESSION_MAX_AGE)
    except signing.BadSignature:
        return None
    return Customer.objects.filter(pk=data.get("c")).first()


def _hash(phone, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


def send_code(cust: Customer, raw_phone: str, ip=None) -> None:
    phone = normalize_phone(raw_phone)
    now = timezone.now()
    last = PhoneOTP.objects.filter(customer=cust).first()
    if last and now - last.created_at < RESEND_GAP:
        raise AccountError("Please wait a few seconds before asking for another code.", "too_soon", 429)
    if PhoneOTP.objects.filter(phone=phone, created_at__gt=now - timedelta(hours=1)).count() >= MAX_PER_PHONE_HOUR:
        raise AccountError("Too many codes sent to this number. Try again in an hour.", "phone_limit", 429)
    if PhoneOTP.objects.filter(customer=cust, created_at__gt=now - timedelta(days=1)).count() >= MAX_PER_CUSTOMER_DAY:
        raise AccountError("Daily code limit reached. Try again tomorrow.", "daily_limit", 429)
    code = f"{secrets.randbelow(10**6):06d}"
    otp = PhoneOTP.objects.create(customer=cust, phone=phone, code_hash=_hash(phone, code), expires_at=now + OTP_TTL)
    try:
        sms.send_otp_sms(phone, code)
    except sms.SMSError as exc:
        otp.delete()  # a failed send must not count against the user's limits
        AuditLog.log("otp.send_failed", actor=cust.email, ip=ip)
        raise AccountError("We could not send the SMS right now. Please try again shortly.", "sms_failed", 503) from exc
    AuditLog.log("otp.sent", actor=cust.email, ip=ip, phone_tail=phone[-4:])


def verify_code(cust: Customer, raw_phone: str, code: str, ip=None) -> Customer:
    phone = normalize_phone(raw_phone)
    otp = PhoneOTP.objects.filter(customer=cust, phone=phone, consumed=False).first()
    if otp is None or otp.expires_at < timezone.now():
        raise AccountError("That code has expired. Request a new one.", "code_expired")
    if otp.attempts >= MAX_ATTEMPTS:
        raise AccountError("Too many wrong attempts. Request a new code.", "too_many_attempts", 429)
    otp.attempts += 1
    otp.save(update_fields=["attempts"])
    if not hmac.compare_digest(otp.code_hash, _hash(phone, str(code).strip())):
        AuditLog.log("otp.wrong", actor=cust.email, ip=ip)
        raise AccountError("Incorrect code.", "wrong_code")
    otp.consumed = True
    otp.save(update_fields=["consumed"])
    cust.phone, cust.phone_verified_at = phone, timezone.now()
    cust.save(update_fields=["phone", "phone_verified_at"])
    AuditLog.log("otp.verified", actor=cust.email, ip=ip, phone_tail=phone[-4:])
    return cust
