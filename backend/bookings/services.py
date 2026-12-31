import io
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import qrcode
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Max, Sum
from django.db.models import Q as models_Q
from django.utils import timezone

from events.models import Event, TicketType

from .models import AuditLog, Booking, Ticket

TWO = Decimal("0.01")


class BookingError(Exception):
    def __init__(self, message, code="booking_error", booking=None):
        super().__init__(message)
        self.message, self.code = message, code
        self.booking = booking  # who the refusal is about, shown to gate staff only


def compute_price(ticket_type: TicketType, quantity: int) -> dict:
    """Server-side pricing. The frontend's numbers are display-only."""
    event = ticket_type.event
    subtotal = (ticket_type.price * quantity).quantize(TWO, ROUND_HALF_UP)
    tax = (subtotal * event.tax_percent / 100).quantize(TWO, ROUND_HALF_UP)
    fee = (subtotal * event.convenience_fee_percent / 100 + event.platform_fee).quantize(
        TWO, ROUND_HALF_UP)
    return {"subtotal": subtotal, "tax": tax, "fee": fee, "total": subtotal + tax + fee}


def expire_stale_bookings(now=None) -> int:
    """Release lapsed holds."""
    now = now or timezone.now()
    lapsed = Booking.objects.filter(status=Booking.Status.PENDING, expires_at__lte=now)
    return Booking.objects.filter(status=Booking.Status.PENDING, expires_at__lte=now).update(
        status=Booking.Status.EXPIRED
    )


MAX_OPEN_HOLDS = 3  # unpaid bookings one phone/email may hold at once (stops bots hoarding stock)


def _reserve(*, ticket_type_id, quantity, name, phone, email, accept_terms, idempotency_key, customer=None):
    """Short DB transaction: validate, lock stock row, create the PENDING booking (the hold)."""
    if not accept_terms:
        raise BookingError("Terms and conditions must be accepted.", "terms_not_accepted")
    if idempotency_key and len(idempotency_key) > 64:
        raise BookingError("Invalid Idempotency-Key.", "invalid_idempotency_key")
    with transaction.atomic():
        if idempotency_key:
            existing = Booking.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                if (existing.ticket_type_id, existing.quantity, existing.customer_email.lower()) != (
                        ticket_type_id, quantity, email.lower()):
                    raise BookingError("Idempotency-Key was already used for a different booking.", "idempotency_conflict")
                return existing, False
        # Lock the ticket type row so concurrent buyers cannot oversell (PostgreSQL row lock).
        tt = TicketType.objects.select_for_update().select_related("event").filter(pk=ticket_type_id).first()
        now = timezone.now()
        if tt is None or not tt.on_sale(now):
            raise BookingError("This ticket is not currently on sale.", "not_on_sale")
        if not (tt.min_per_booking <= quantity <= tt.max_per_booking):
            raise BookingError(
                f"Quantity must be between {tt.min_per_booking} and {tt.max_per_booking}.", "invalid_quantity")
        open_holds = Booking.objects.filter(status=Booking.Status.PENDING, expires_at__gt=now).filter(
            models_Q(customer_phone=phone) | models_Q(customer_email__iexact=email)).count()
        if open_holds >= MAX_OPEN_HOLDS:
            raise BookingError("You already have unpaid bookings in progress. Please complete or wait for them to expire.",
                               "too_many_holds")
        cap = tt.event.max_tickets_per_person
        if cap:
            held = Booking.objects.filter(event=tt.event).filter(
                models_Q(status=Booking.Status.PAID) | models_Q(status=Booking.Status.PENDING, expires_at__gt=now)
            ).filter(models_Q(customer_phone=phone) | models_Q(customer_email__iexact=email)
                     ).aggregate(n=Sum("quantity"))["n"] or 0
            if held + quantity > cap:
                left = max(cap - held, 0)
                raise BookingError(
                    f"Limit is {cap} tickets per mobile number / email. You can book {left} more.", "person_limit")
        if tt.available(now) < quantity:
            raise BookingError("Not enough tickets available.", "sold_out")
        price = compute_price(tt, quantity)
        booking = Booking.objects.create(
            event=tt.event, ticket_type=tt, quantity=quantity,
            customer=customer, customer_name=name, customer_phone=phone, customer_email=email,
            unit_price=tt.price, idempotency_key=idempotency_key or None, terms_accepted_at=now,
            expires_at=now + timedelta(minutes=settings.BOOKING_HOLD_MINUTES), **price,
        )
        return booking, True


def create_booking(*, ticket_type_id, quantity, name, phone, email, accept_terms, idempotency_key=None, ip=None,
                   customer=None):
    expire_stale_bookings()  # lazy cleanup: no scheduler required
    booking, created = _reserve(ticket_type_id=ticket_type_id, quantity=quantity, name=name, phone=phone,
                                email=email, accept_terms=accept_terms, idempotency_key=idempotency_key,
                                customer=customer)
    if created:
        Booking.objects.filter(pk=booking.pk).update(payment_method=Booking.Method.UPI)
        AuditLog.log("booking.created", target=booking.reference, ip=ip, quantity=booking.quantity,
                     total=str(booking.total), mode="upi")
    return booking, None


# ---- QR / check-in ----
# One QR per booking covers every guest. Staff admit some or all guests; each admitted guest is a Ticket row
# marked checked in, so a booking can never admit more guests than it paid for.

def booking_qr_payload(booking: Booking) -> str:
    return signing.dumps({"b": booking.reference}, salt=settings.TICKET_SIGNING_SALT, compress=True)


def booking_qr_png(booking: Booking) -> bytes:
    img = qrcode.make(booking_qr_payload(booking), box_size=8, border=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# kept for per-ticket codes issued earlier
def qr_payload(ticket: Ticket) -> str:
    return signing.dumps({"t": ticket.ticket_id}, salt=settings.TICKET_SIGNING_SALT, compress=True)


def qr_png(ticket: Ticket) -> bytes:
    img = qrcode.make(qr_payload(ticket), box_size=8, border=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _clock(dt) -> str:
    return timezone.localtime(dt).strftime("%d %b, %I:%M %p")


def refusal(booking: Booking):
    """Why this booking may not enter, as (code, message for gate staff), or None if it is a paid ticket."""
    st = Booking.Status
    if booking.status == st.PAID:
        return None
    if booking.status == st.CANCELLED:
        return "cancelled", "This booking was cancelled by the organiser, so its ticket no longer works."
    claimed = booking.upi_submitted_at
    if booking.status == st.PENDING and booking.expires_at > timezone.now():
        if claimed:
            return "awaiting_confirmation", (
                f"Payment not confirmed yet. The guest said they paid by UPI on {_clock(claimed)}. "
                "The admin must check the bank and press Confirm in the console, then try again.")
        return "unpaid", "Not paid. The guest started a booking but has not paid for it."
    if booking.status == st.FAILED:
        return "payment_failed", "The payment for this booking failed, so no ticket was issued."
    if claimed:
        return "expired", (
            f"Booking expired. The guest said they paid by UPI on {_clock(claimed)}, but it was never confirmed. "
            "If the money arrived, the admin can press Confirm in the console.")
    return "expired", "Booking expired. It was not paid in time, so no ticket was issued."


def _check_last_entry(booking: Booking):
    last = booking.event.last_entry_at
    if last and timezone.now() > last:
        raise BookingError(f"Last entry was {_clock(last)}, so the gate is closed. The ticket is valid. "
                           "Only the admin can allow entry, by changing the last entry time in the console.",
                           "entry_closed", booking=booking)


def _resolve(code: str, lock=False, reference=None):
    """Return (booking, only_ticket_or_None) for a scanned code (or a reference picked from the staff search),
    or raise BookingError with the specific reason."""
    qs = Booking.objects.select_related("ticket_type", "event")
    if lock:
        qs = qs.select_for_update(of=("self",))
    only = None
    if reference:
        booking = qs.filter(reference=str(reference)).first()
    else:
        code = str(code or "").strip()
        try:
            data = signing.loads(code, salt=settings.TICKET_SIGNING_SALT)
        except signing.BadSignature:
            if code.lower().startswith("upi:"):
                raise BookingError("This is a UPI payment QR, not a ticket. Ask the guest to open My tickets.",
                                   "payment_qr")
            raise BookingError("Not a GRK Retreat ticket. This QR was not issued by us, or it was changed.",
                               "invalid_ticket")
        if "b" in data:
            booking = qs.filter(reference=data["b"]).first()
        else:
            only = Ticket.objects.filter(ticket_id=data.get("t")).first()
            booking = qs.filter(pk=only.booking_id).first() if only else None
    if booking is None:
        raise BookingError("Booking not found. It was deleted from our records.", "not_found")
    why = refusal(booking)
    if why:
        raise BookingError(why[1], why[0], booking=booking)
    return booking, only


def search_guests(q: str) -> dict:
    """Gate search by serial, booking reference, mobile number or name. Paid bookings come first."""
    from .serials import parse_label

    q = " ".join(str(q or "").split())
    if len(q) < 3:
        raise BookingError("Type at least 3 letters or digits.", "query_too_short")
    label = q.upper().split("-")[0].strip()
    looks_serial = label[:1] == "A" and label[1:].isdigit()
    qs = Booking.objects.select_related("ticket_type").prefetch_related("tickets__checked_in_by")
    if looks_serial:
        n = parse_label(label)
        found = qs.filter(tickets__serial=n) if n else qs.none()
    else:
        cond = models_Q(reference__icontains=q) | models_Q(customer_name__icontains=q)
        digits = "".join(c for c in q if c.isdigit())
        if len(digits) >= 3 and not any(c.isalpha() for c in q):
            cond |= models_Q(customer_phone__icontains=digits[-10:])
        found = qs.filter(cond)
    found = found.distinct()
    paid = list(found.filter(status=Booking.Status.PAID)[:SEARCH_LIMIT + 1])
    rest = list(found.exclude(status=Booking.Status.PAID)[:SEARCH_LIMIT + 1])
    rows = paid + rest
    message = ""
    if not rows:
        message = ("This serial number is not genuine. No ticket has it." if looks_serial and not n
                   else "No booking found. Try the mobile number or the name used for booking.")
    out = []
    for b in rows[:SEARCH_LIMIT]:
        why = refusal(b)
        out.append({**_summary(b), "status": b.status, "quantity": b.quantity,
                    "reason_code": why[0] if why else None, "reason": why[1] if why else None})
    return {"results": out, "more": len(rows) > SEARCH_LIMIT, "message": message}


SEARCH_LIMIT = 20


def serial_range(tickets) -> str:
    nums = sorted(t.serial for t in tickets if t.serial)
    if not nums:
        return ""
    from .serials import make_label
    return make_label(nums[0]) if len(nums) == 1 else f"{make_label(nums[0])}-{make_label(nums[-1])}"


def _summary(booking: Booking) -> dict:
    tickets = [t for t in booking.tickets.all() if t.status != Ticket.Status.VOID]
    admitted = sum(1 for t in tickets if t.status == Ticket.Status.CHECKED_IN)
    last = max((t for t in tickets if t.checked_in_at), key=lambda t: t.checked_in_at, default=None)
    return {
        "serials": serial_range(tickets), "reference": booking.reference, "holder": booking.customer_name, "phone": booking.customer_phone,
        "ticket_type": booking.ticket_type.name, "guests": len(tickets), "admitted": admitted,
        "remaining": len(tickets) - admitted, "last_checkin_at": last.checked_in_at if last else None,
        "last_checkin_by": last.checked_in_by.username if last and last.checked_in_by else "",
    }


def _log_refusal(e: BookingError, staff_user, ip):
    """Written outside the check-in transaction, because raising rolls that back."""
    action = {"invalid_ticket": "checkin.invalid", "already_checked_in": "checkin.duplicate"}.get(e.code, "checkin.refused")
    AuditLog.log(action, actor=staff_user, target=e.booking.reference if e.booking else "", ip=ip, reason=e.code)


def lookup_booking(code: str, staff_user, ip=None, reference=None) -> dict:
    try:
        booking, _ = _resolve(code, reference=reference)
        info = _summary(booking)
        if info["remaining"]:
            _check_last_entry(booking)
    except BookingError as e:
        _log_refusal(e, staff_user, ip)
        raise
    return info


def check_in(code: str, staff_user, ip=None, admit=None, reference=None):
    try:
        return _check_in(code, staff_user, ip=ip, admit=admit, reference=reference)
    except BookingError as e:
        if e.code != "invalid_count":
            _log_refusal(e, staff_user, ip)
        raise


@transaction.atomic
def _check_in(code: str, staff_user, ip=None, admit=None, reference=None):
    booking, only = _resolve(code, lock=True, reference=reference)
    pending = list(booking.tickets.select_for_update().filter(status=Ticket.Status.VALID).order_by("id"))
    if only is not None:  # legacy single-ticket code admits exactly that ticket
        pending, admit = [t for t in pending if t.id == only.id], 1
    if not pending:
        raise BookingError("All guests on this ticket are already checked in.", "already_checked_in", booking=booking)
    _check_last_entry(booking)
    n = len(pending) if admit is None else int(admit)
    if n < 1 or n > len(pending):
        raise BookingError(f"Only {len(pending)} guest(s) left to admit.", "invalid_count")
    now = timezone.now()
    for t in pending[:n]:
        t.status, t.checked_in_at, t.checked_in_by = Ticket.Status.CHECKED_IN, now, staff_user
        t.save()
    AuditLog.log("checkin.ok", actor=staff_user, target=booking.reference, ip=ip, admitted=n,
                 **({"without_qr": True} if reference else {}))
    return {**_summary(booking), "just_admitted": n}


def undo_check_in(reference, actor, count, ip=None) -> dict:
    """Superuser: take back the latest `count` entries on a booking, so those guests can be admitted again."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(reference=reference).first()
        if booking is None:
            raise BookingError("Booking not found.", "not_found")
        entered = list(booking.tickets.select_for_update().filter(status=Ticket.Status.CHECKED_IN)
                       .order_by("-checked_in_at", "-id"))
        if not 1 <= count <= len(entered):
            raise BookingError(f"{len(entered)} guest(s) have entered on this booking, so {count} cannot be undone.",
                               "invalid_count")
        for t in entered[:count]:
            t.status, t.checked_in_at, t.checked_in_by = Ticket.Status.VALID, None, None
            t.save(update_fields=["status", "checked_in_at", "checked_in_by"])
        AuditLog.log("checkin.undone", actor=actor, target=booking.reference, ip=ip, undone=count)
    return _summary(booking)


def normalize_phone(p: str) -> str:
    digits = "".join(c for c in (p or "") if c.isdigit())
    return digits[-10:]


def send_ticket_email(booking: Booking):
    """Best-effort: emails the permanent ticket link. Never raises (payment must not fail over email)."""
    import logging

    from django.core.mail import send_mail

    if not settings.EMAIL_HOST:
        return
    try:
        link = f"{settings.FRONTEND_URL}/booking/{booking.reference}?token={booking.access_token}"
        serials = serial_range(list(booking.tickets.all()))
        send_mail(
            f"Your tickets for {booking.event.name} ({serials})",
            f"Hi {booking.customer_name},\n\nYour booking is confirmed.\nTickets: {serials} "
            f"({booking.quantity} guest{'s' if booking.quantity > 1 else ''})\n\n"
            f"Open your QR code any time: {link}\n\nShow the QR at the gate.\n",
            None, [booking.customer_email], fail_silently=True,
        )
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("ticket email failed for %s", booking.reference)


def admin_confirm(reference, actor, ip=None):
    """Superuser 'push it': issue tickets for a booking that never got confirmed (e.g. money received, ticket missing)."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(reference=reference).first()
        if booking is None:
            raise BookingError("Booking not found.", "not_found")
        if booking.status == Booking.Status.PAID:
            raise BookingError("This booking is already confirmed.", "already_paid")
        if booking.status == Booking.Status.CANCELLED:
            raise BookingError("Cancelled bookings cannot be confirmed. Create a new booking instead.", "cancelled")
        tt = TicketType.objects.select_for_update().get(pk=booking.ticket_type_id)
        already_counted = booking.status == Booking.Status.PENDING and booking.expires_at > timezone.now()
        if booking.channel == Booking.Channel.OFFLINE:
            over = tt.sold_or_held(channel="offline") + booking.quantity > tt.offline_inventory
        else:
            over = tt.sold_or_held() + booking.quantity > tt.total_inventory
        if not already_counted and over:
            raise BookingError("Not enough tickets left to confirm this booking. Increase stock first.", "sold_out")
        previous = booking.status
        booking.status = Booking.Status.PAID
        booking.paid_at = booking.paid_at or timezone.now()
        booking.save(update_fields=["status", "paid_at"])
        if not booking.tickets.exists():
            Event.objects.select_for_update().get(pk=booking.event_id)
            last = Ticket.objects.aggregate(m=Max("serial"))["m"] or 0
            Ticket.objects.bulk_create([Ticket(booking=booking, serial=last + i) for i in range(1, booking.quantity + 1)])
        else:
            booking.tickets.filter(status=Ticket.Status.VOID).update(status=Ticket.Status.VALID)
        AuditLog.log("booking.admin_confirmed", actor=actor, target=booking.reference, ip=ip, previous=previous)
        transaction.on_commit(lambda: send_ticket_email(booking))
        from . import whatsapp
        whatsapp.send_guest_ticket(booking)
    return booking


def admin_cancel(reference, actor, reason="", ip=None):
    """Superuser: cancel a booking. Tickets are voided (QR stops working) and seats go back on sale."""
    with transaction.atomic():
        booking = Booking.objects.select_for_update().filter(reference=reference).first()
        if booking is None:
            raise BookingError("Booking not found.", "not_found")
        if booking.status == Booking.Status.CANCELLED:
            raise BookingError("Already cancelled.", "already_cancelled")
        if booking.tickets.filter(status=Ticket.Status.CHECKED_IN).exists():
            raise BookingError("A guest on this booking has already entered, so it cannot be cancelled.", "already_admitted")
        previous = booking.status
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status"])
        booking.tickets.update(status=Ticket.Status.VOID)
        AuditLog.log("booking.admin_cancelled", actor=actor, target=booking.reference, ip=ip,
                     previous=previous, reason=reason[:200], amount=str(booking.total))
    return booking


def counter_sale(*, seller, ticket_type_id, quantity, name, phone, method, ip=None):
    """Offline sale at the counter: cash or UPI collected by hand. Issues the same QR ticket as an online booking."""
    if method not in (Booking.Method.CASH, Booking.Method.UPI):
        raise BookingError("Choose cash or UPI.", "invalid_method")
    if not 1 <= quantity <= 50:
        raise BookingError("Quantity must be between 1 and 50.", "invalid_quantity")
    with transaction.atomic():
        tt = TicketType.objects.select_for_update().select_related("event").filter(pk=ticket_type_id).first()
        if tt is None or not tt.is_active:
            raise BookingError("This ticket type is not available.", "not_on_sale")
        if tt.offline_available() < quantity:
            raise BookingError(f"Only {tt.offline_available()} counter ticket(s) left.", "sold_out")
        price = compute_price(tt, quantity)
        price["fee"] = Decimal("0.00")  # the online convenience fee does not apply at the counter
        price["total"] = price["subtotal"] + price["tax"]
        now = timezone.now()
        booking = Booking.objects.create(
            event=tt.event, ticket_type=tt, quantity=quantity, channel=Booking.Channel.OFFLINE,
            payment_method=method, sold_by=seller, status=Booking.Status.PAID,
            customer_name=name, customer_phone=phone, customer_email="", unit_price=tt.price,
            terms_accepted_at=now, expires_at=now, paid_at=now, **price,
        )
        Event.objects.select_for_update().get(pk=booking.event_id)
        last = Ticket.objects.aggregate(m=Max("serial"))["m"] or 0
        Ticket.objects.bulk_create([Ticket(booking=booking, serial=last + i) for i in range(1, quantity + 1)])
        AuditLog.log("booking.counter_sale", actor=seller.username, target=booking.reference, ip=ip,
                     method=method, quantity=quantity, total=str(booking.total))
    return booking


def submit_utr(booking: Booking, utr: str, ip=None) -> Booking:
    """Guest says they paid by UPI and gives the 12-digit transaction id. Seats stay held until an admin confirms."""
    utr = "".join((utr or "").split())
    if utr and not (utr.isdigit() and len(utr) == 12):  # the UTR is optional, but if given it must be valid
        raise BookingError("The UPI transaction ID (UTR) must be 12 digits, or leave it empty.", "invalid_utr")
    with transaction.atomic():
        b = Booking.objects.select_for_update().get(pk=booking.pk)
        if b.status == Booking.Status.PAID:
            raise BookingError("This booking is already confirmed.", "already_paid")
        if b.status != Booking.Status.PENDING:
            raise BookingError("This booking has expired. Please book again.", "expired")
        if utr and Booking.objects.filter(upi_utr=utr).exclude(pk=b.pk).exists():
            raise BookingError("This transaction ID was already used for another booking.", "utr_used")
        now = timezone.now()
        b.upi_utr, b.upi_submitted_at = (utr or None), now
        b.expires_at = now + timedelta(hours=settings.UPI_HOLD_HOURS)
        b.save(update_fields=["upi_utr", "upi_submitted_at", "expires_at"])
        AuditLog.log("payment.utr_submitted", target=b.reference, ip=ip, utr=utr, total=str(b.total))
        from . import whatsapp
        whatsapp.notify_payment_claimed(b)
    return b


def upi_account(event) -> tuple[str, str]:
    """(UPI ID, payee name): the event's own settings win, else the UPI_ID / UPI_PAYEE_NAME variables."""
    return (event.upi_id or settings.UPI_ID, event.upi_payee_name or settings.UPI_PAYEE_NAME or event.name)


def upi_link(booking: Booking) -> str:
    from urllib.parse import quote

    ev = booking.event
    pa, pn = upi_account(ev)
    return (f"upi://pay?pa={quote(pa)}&pn={quote(pn)}"
            f"&am={booking.total}&cu=INR&tn={quote(booking.reference)}")
