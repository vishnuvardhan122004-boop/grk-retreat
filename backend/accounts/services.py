import re
import unicodedata
from datetime import timedelta

from django.core import signing
from django.utils import timezone
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

from bookings.models import AuditLog

from .models import Customer

SESSION_SALT = "grk-customer-session"
SESSION_MAX_AGE = 30 * 24 * 3600
MAX_FAILS = 5
LOCK_FOR = timedelta(minutes=15)
MIN_PASSWORD = 8
_DUMMY_HASH = None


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


def clean_name(raw: str) -> str:
    v = re.sub(r"\s+", " ", raw or "").strip()
    ok = len(v) >= 2 and v[0].isalpha() and all(
        c.isalpha() or c in " .'-" or unicodedata.category(c) in ("Mn", "Mc") for c in v)
    if not ok:
        raise AccountError("Enter your full name using letters only (at least 2).", "invalid_name")
    return v[:120]


def clean_email(raw: str) -> str:
    v = (raw or "").strip().lower()
    try:
        validate_email(v)
    except ValidationError:
        raise AccountError("Enter a valid email address.", "invalid_email")
    return v


def check_password_strength(pw: str, phone: str = "") -> None:
    if len(pw or "") < MIN_PASSWORD:
        raise AccountError(f"Password must be at least {MIN_PASSWORD} characters.", "weak_password")
    if len(pw) > 128:
        raise AccountError("Password is too long.", "weak_password")
    if pw.isdigit() or (phone and phone in pw):
        raise AccountError("Choose a password that is not just digits or your mobile number.", "weak_password")


def register(*, name, phone, email, password, ip=None) -> Customer:
    phone, name, email = normalize_phone(phone), clean_name(name), clean_email(email)
    check_password_strength(password, phone)
    if Customer.objects.filter(phone=phone).exists():
        raise AccountError("An account with this mobile number already exists. Please log in.", "phone_taken", 409)
    cust = Customer(phone=phone, name=name, email=email, last_login_at=timezone.now())
    cust.set_password(password)
    cust.save()
    AuditLog.log("customer.register", actor=phone, ip=ip)
    return cust


def login(phone_raw, password, ip=None) -> Customer:
    global _DUMMY_HASH
    bad = AccountError("Incorrect mobile number or password.", "bad_credentials", 401)
    try:
        phone = normalize_phone(phone_raw)
    except AccountError:
        raise bad
    cust = Customer.objects.filter(phone=phone).first()
    now = timezone.now()
    if cust is None:
        # Spend the same time as a real check so response timing does not reveal registered numbers.
        if _DUMMY_HASH is None:
            from django.contrib.auth.hashers import make_password
            _DUMMY_HASH = make_password("dummy-password")
        from django.contrib.auth.hashers import check_password
        check_password(password or "", _DUMMY_HASH)
        raise bad
    if cust.locked_until and cust.locked_until > now:
        raise AccountError("Too many wrong attempts. Try again in 15 minutes, or ask the organiser to reset your password.",
                           "locked", 429)
    if not cust.check_password(password or ""):
        cust.failed_logins += 1
        if cust.failed_logins >= MAX_FAILS:
            cust.failed_logins, cust.locked_until = 0, now + LOCK_FOR
            AuditLog.log("customer.locked", actor=phone, ip=ip)
        cust.save(update_fields=["failed_logins", "locked_until"])
        raise bad
    cust.failed_logins, cust.locked_until, cust.last_login_at = 0, None, now
    cust.save(update_fields=["failed_logins", "locked_until", "last_login_at"])
    AuditLog.log("customer.login", actor=phone, ip=ip)
    return cust


def change_password(cust: Customer, old, new, ip=None) -> None:
    if not cust.check_password(old or ""):
        raise AccountError("Current password is incorrect.", "bad_credentials", 400)
    check_password_strength(new, cust.phone)
    cust.set_password(new)
    cust.must_change_password = False
    cust.save(update_fields=["password", "must_change_password"])
    AuditLog.log("customer.password_changed", actor=cust.phone, ip=ip)


def admin_reset_password(cust: Customer, actor: str, ip=None) -> str:
    """Issues a random temporary password (shown once to the admin, who passes it on to the guest)."""
    import secrets
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    temp = "".join(secrets.choice(alphabet) for _ in range(8))
    cust.set_password(temp)
    cust.must_change_password = True
    cust.failed_logins, cust.locked_until = 0, None
    cust.save(update_fields=["password", "must_change_password", "failed_logins", "locked_until"])
    AuditLog.log("customer.password_reset", actor=actor, ip=ip, target=cust.phone)
    return temp


def _fingerprint(cust: Customer) -> str:
    return cust.password[-12:]  # changes whenever the password changes, so old sessions die


def issue_session(cust: Customer) -> str:
    return signing.dumps({"c": cust.pk, "f": _fingerprint(cust)}, salt=SESSION_SALT)


def customer_from_session(token: str):
    try:
        data = signing.loads(token, salt=SESSION_SALT, max_age=SESSION_MAX_AGE)
    except signing.BadSignature:
        return None
    cust = Customer.objects.filter(pk=data.get("c")).first()
    return cust if cust and data.get("f") == _fingerprint(cust) else None
