"""Ticket serial labels such as A004712.

The database keeps a plain sequential number. The label shown to guests is
"A" + first half of the zero-padded number + a 2-digit secret code + second half,
e.g. number 12 -> body "0012" -> "A" "00" "47" "12". The code is an HMAC of the
number using the server secret, so only the GRK team (via the staff scanner or
console search) can tell a real serial from a made-up one.
"""
import hashlib
import hmac

from django.conf import settings


def _code(n: int) -> str:
    key = (getattr(settings, "SERIAL_SECRET", "") or settings.SECRET_KEY).encode()
    digest = hmac.new(key, f"grk-serial:{n}".encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 100:02d}"


def make_label(n: int) -> str:
    body = f"{n:04d}"
    h = len(body) // 2
    return f"A{body[:h]}{_code(n)}{body[h:]}"


def parse_label(text: str):
    """Return the sequence number for a genuine label, else None."""
    t = (text or "").strip().upper()
    if not (t.startswith("A") and t[1:].isdigit() and len(t) >= 7):
        return None
    digits = t[1:]
    body_len = len(digits) - 2
    h = body_len // 2
    n = int(digits[:h] + digits[h + 2:])
    return n if n > 0 and make_label(n) == t else None
