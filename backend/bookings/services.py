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

from . import gateway
from .models import AuditLog, Booking, Payment, Ticket

TWO = Decimal("0.01")


class BookingError(Exception):
    def __init__(self, message, code="booking_error"):
        super().__init__(message)
        self.message, self.code = message, code


def compute_price(ticket_type: TicketType, quantity: int) -> dict:
    """Server-side pricing. The frontend's numbers are display-only."""
    event = ticket_type.event
    subtotal = (ticket_type.price * quantity).quantize(TWO, ROUND_HALF_UP)
    tax = (subtotal * event.tax_percent / 100).quantize(TWO, ROUND_HALF_UP)
    fee = (subtotal * event.convenience_fee_percent / 100).quantize(TWO, ROUND_HALF_UP)
    return {"subtotal": subtotal, "tax": tax, "fee": fee, "total": subtotal + tax + fee}


def expire_stale_bookings(now=None) -> int:
    """Release lapsed holds. Anything that might have been paid is reconciled with Razorpay first."""
    now = now or timezone.now()
    lapsed = Booking.objects.filter(status=Booking.Status.PENDING, expires_at__lte=now)
    for b in lapsed.prefetch_related("payments")[:50]:
        reconcile(b)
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
    if settings.PAYMENT_MODE == "upi":
        if created:
            Booking.objects.filter(pk=booking.pk).update(payment_method=Booking.Method.UPI)
            AuditLog.log("booking.created", target=booking.reference, ip=ip, quantity=booking.quantity,
                         total=str(booking.total), mode="upi")
        return booking, None
    if not created:
        existing = booking.payments.first()
        if existing is None:
            raise BookingError("That attempt did not start. Please try again.", "gateway_error")
        return booking, existing
    # The Razorpay call happens OUTSIDE the transaction so no DB lock/connection is held during network I/O.
    paise = int(booking.total * 100)
    try:
        if settings.PAYMENT_MODE == "cashfree":
            phone = normalize_phone(booking.customer_phone)
            cf = gateway.cashfree_create_order(
                f"cf_{booking.reference}", paise, f"c{booking.customer_id or booking.pk}", booking.customer_name,
                booking.customer_email or "", phone,
                f"{settings.FRONTEND_URL}/booking/{booking.reference}?token={booking.access_token}",
                f"{settings.PUBLIC_API_URL}/api/v1/payments/cashfree/webhook/",
            )
            order = {"id": cf["order_id"], "cashfree_session": cf["payment_session_id"]}
        elif settings.PAYMENT_MODE == "link":
            # Hosted page on Razorpay's domain; the id is stored in the order-id column (plink_...).
            phone = normalize_phone(booking.customer_phone) if getattr(booking, "customer_phone", "") else ""
            order = gateway.create_payment_link(
                paise, booking.reference, f"{booking.event.name} - {booking.quantity} ticket(s)",
                f"{settings.FRONTEND_URL}/booking/{booking.reference}?token={booking.access_token}",
                name=booking.customer_name, email=booking.customer_email or "",
                contact=f"+91{phone}" if len(phone) == 10 else "",
            )
            order["payment_url"] = order.get("short_url")
        else:
            order = gateway.create_order(paise, booking.reference)
    except Exception as exc:  # gateway failure: release the hold immediately
        # Free the idempotency key too, so the guest's retry starts a fresh booking instead of the dead one.
        Booking.objects.filter(pk=booking.pk).update(status=Booking.Status.CANCELLED, idempotency_key=None)
        detail = str(exc)[:200] if isinstance(exc, gateway.GatewayError) else type(exc).__name__
        AuditLog.log("booking.gateway_error", target=booking.reference, ip=ip, error=detail)
        raise BookingError(
            "Payment gateway unavailable. Please try again." + (f" ({detail})" if isinstance(exc, gateway.GatewayError) else ""),
            "gateway_error") from exc
    payment = Payment.objects.create(booking=booking, razorpay_order_id=order["id"], amount_paise=paise)
    payment.payment_url = order.get("payment_url")  # not stored; only returned to the guest right now
    payment.cashfree_session = order.get("cashfree_session")
    AuditLog.log("booking.created", target=booking.reference, ip=ip, quantity=booking.quantity, total=str(booking.total))
    return booking, payment


def reconcile(booking: Booking) -> Booking:
    """Recover from a lost browser callback/webhook: ask Razorpay whether the order was actually paid."""
    if booking.status not in (Booking.Status.PENDING, Booking.Status.EXPIRED):
        return booking
    for pay in booking.payments.all():
        if pay.razorpay_order_id.startswith("cf_"):
            if cashfree_confirm(booking, pay, source="reconcile"):
                return Booking.objects.get(pk=booking.pk)
            continue
        if pay.razorpay_order_id.startswith("plink_"):
            try:
                link = gateway.fetch_payment_link(pay.razorpay_order_id)
            except Exception:  # noqa: BLE001
                continue
            if link.get("status") == "paid" and link.get("amount_paid") == pay.amount_paise:
                pid = next((x.get("payment_id") for x in link.get("payments") or [] if x.get("payment_id")), None)
                try:
                    return mark_paid(booking.pk, pid or f"link:{pay.razorpay_order_id}", pay.razorpay_order_id,
                                     source="reconcile", signature_verified=True)
                except BookingError:
                    pass
            continue
        try:
            items = gateway.order_payments(pay.razorpay_order_id)
        except Exception:  # noqa: BLE001 - gateway down: try again on next poll
            continue
        for item in items:
            if item.get("status") == "captured" and item.get("amount") == pay.amount_paise:
                try:
                    return mark_paid(booking.pk, item["id"], pay.razorpay_order_id, source="reconcile",
                                     signature_verified=True)
                except BookingError:
                    pass
    return Booking.objects.get(pk=booking.pk)


def cashfree_confirm(booking: Booking, pay: Payment, *, source: str) -> bool:
    """Ask Cashfree (server to server) whether the order is paid; never trusts the browser or webhook body."""
    try:
        order = gateway.cashfree_fetch_order(pay.razorpay_order_id)
        if order.get("order_status") != "PAID" or round(float(order.get("order_amount", 0)) * 100) != pay.amount_paise:
            return False
        items = gateway.cashfree_order_payments(pay.razorpay_order_id)
    except Exception:  # noqa: BLE001 - gateway down: next poll retries
        return False
    ok = next((i for i in items if i.get("payment_status") == "SUCCESS"), None)
    pid = str(ok["cf_payment_id"]) if ok and ok.get("cf_payment_id") else f"cf:{pay.razorpay_order_id}"
    try:
        mark_paid(booking.pk, pid, pay.razorpay_order_id, source=source, signature_verified=True)
    except BookingError:
        return False
    return True


@transaction.atomic
def mark_paid(booking_id, razorpay_payment_id, order_id, *, source, signature_verified=False):
    """Idempotent: safe to call from both client verification and webhooks."""
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    payment = Payment.objects.select_for_update().get(booking=booking, razorpay_order_id=order_id)
    if booking.status == Booking.Status.PAID:
        return booking
    if payment.amount_paise != int(booking.total * 100):
        raise BookingError("Amount mismatch.", "amount_mismatch")

    payment.razorpay_payment_id = razorpay_payment_id
    payment.status = Payment.Status.CAPTURED
    payment.signature_verified = payment.signature_verified or signature_verified
    payment.save()

    # Money was received, so tickets are always issued (even if the hold lapsed meanwhile).
    booking.status = Booking.Status.PAID
    booking.paid_at = timezone.now()
    booking.save(update_fields=["status", "paid_at"])
    # Sequential serials (A1, A2, ...). Serialised by locking the event row; unique constraint is the backstop.
    Event.objects.select_for_update().get(pk=booking.event_id)
    last = Ticket.objects.aggregate(m=Max("serial"))["m"] or 0
    Ticket.objects.bulk_create(
        [Ticket(booking=booking, serial=last + i) for i in range(1, booking.quantity + 1)]
    )
    AuditLog.log("booking.paid", target=booking.reference, source=source)
    transaction.on_commit(lambda: send_ticket_email(booking))
    return booking


def mark_failed(order_id, payment_id=None):
    payment = Payment.objects.filter(razorpay_order_id=order_id).select_related("booking").first()
    if payment and payment.booking.status == Booking.Status.PENDING and payment.status != Payment.Status.CAPTURED:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
        # Booking stays PENDING until expiry so the customer can retry the same order.
        AuditLog.log("payment.failed", target=payment.booking.reference)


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


def _resolve(code: str, staff_user, ip, lock=False):
    """Return (booking, only_ticket_or_None) for a scanned code, or raise BookingError."""
    try:
        data = signing.loads(code or "", salt=settings.TICKET_SIGNING_SALT)
    except signing.BadSignature:
        AuditLog.log("checkin.invalid", actor=staff_user, ip=ip)
        raise BookingError("Invalid ticket.", "invalid_ticket")
    qs = Booking.objects.select_related("ticket_type", "event")
    if lock:
        qs = qs.select_for_update(of=("self",))
    only = None
    if "b" in data:
        booking = qs.filter(reference=data["b"]).first()
    else:
        only = Ticket.objects.filter(ticket_id=data.get("t")).first()
        booking = qs.filter(pk=only.booking_id).first() if only else None
    if booking is None or booking.status != Booking.Status.PAID:
        raise BookingError("Invalid ticket.", "invalid_ticket")
    return booking, only


def serial_range(tickets) -> str:
    nums = sorted(t.serial for t in tickets if t.serial)
    if not nums:
        return ""
    from .serials import make_label
    return make_label(nums[0]) if len(nums) == 1 else f"{make_label(nums[0])}-{make_label(nums[-1])}"


def _summary(booking: Booking) -> dict:
    tickets = list(booking.tickets.exclude(status=Ticket.Status.VOID))
    admitted = sum(1 for t in tickets if t.status == Ticket.Status.CHECKED_IN)
    last = max((t.checked_in_at for t in tickets if t.checked_in_at), default=None)
    return {
        "serials": serial_range(tickets), "reference": booking.reference, "holder": booking.customer_name, "phone": booking.customer_phone,
        "ticket_type": booking.ticket_type.name, "guests": len(tickets), "admitted": admitted,
        "remaining": len(tickets) - admitted, "last_checkin_at": last,
    }


def lookup_booking(code: str, staff_user, ip=None) -> dict:
    booking, _ = _resolve(code, staff_user, ip)
    return _summary(booking)


@transaction.atomic
def check_in(code: str, staff_user, ip=None, admit=None):
    booking, only = _resolve(code, staff_user, ip, lock=True)
    pending = list(booking.tickets.select_for_update().filter(status=Ticket.Status.VALID).order_by("id"))
    if only is not None:  # legacy single-ticket code admits exactly that ticket
        pending, admit = [t for t in pending if t.id == only.id], 1
    if not pending:
        AuditLog.log("checkin.duplicate", actor=staff_user, target=booking.reference, ip=ip)
        raise BookingError("All guests on this ticket are already checked in.", "already_checked_in")
    n = len(pending) if admit is None else int(admit)
    if n < 1 or n > len(pending):
        raise BookingError(f"Only {len(pending)} guest(s) left to admit.", "invalid_count")
    now = timezone.now()
    for t in pending[:n]:
        t.status, t.checked_in_at, t.checked_in_by = Ticket.Status.CHECKED_IN, now, staff_user
        t.save()
    AuditLog.log("checkin.ok", actor=staff_user, target=booking.reference, ip=ip, admitted=n)
    return {**_summary(booking), "just_admitted": n}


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
