import io
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import qrcode
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from events.models import TicketType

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
    now = now or timezone.now()
    return Booking.objects.filter(status=Booking.Status.PENDING, expires_at__lte=now).update(
        status=Booking.Status.EXPIRED
    )


@transaction.atomic
def create_booking(*, ticket_type_id, quantity, name, phone, email, accept_terms, idempotency_key=None, ip=None):
    if not accept_terms:
        raise BookingError("Terms and conditions must be accepted.", "terms_not_accepted")
    if idempotency_key:
        existing = Booking.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing, existing.payments.first()

    # Lock the ticket type row so concurrent buyers cannot oversell (PostgreSQL row lock).
    tt = TicketType.objects.select_for_update().select_related("event").filter(pk=ticket_type_id).first()
    now = timezone.now()
    if tt is None or not tt.on_sale(now):
        raise BookingError("This ticket is not currently on sale.", "not_on_sale")
    if not (tt.min_per_booking <= quantity <= tt.max_per_booking):
        raise BookingError(
            f"Quantity must be between {tt.min_per_booking} and {tt.max_per_booking}.", "invalid_quantity"
        )
    if tt.available(now) < quantity:
        raise BookingError("Not enough tickets available.", "sold_out")

    price = compute_price(tt, quantity)
    booking = Booking.objects.create(
        event=tt.event, ticket_type=tt, quantity=quantity,
        customer_name=name, customer_phone=phone, customer_email=email,
        unit_price=tt.price, idempotency_key=idempotency_key or None,
        terms_accepted_at=now,
        expires_at=now + timedelta(minutes=settings.BOOKING_HOLD_MINUTES),
        **price,
    )
    paise = int(price["total"] * 100)
    try:
        order = gateway.create_order(paise, booking.reference)
    except Exception as exc:  # gateway failure: do not keep the hold
        raise BookingError("Payment gateway unavailable. Please try again.", "gateway_error") from exc
    payment = Payment.objects.create(booking=booking, razorpay_order_id=order["id"], amount_paise=paise)
    AuditLog.log("booking.created", target=booking.reference, ip=ip, quantity=quantity, total=str(price["total"]))
    return booking, payment


@transaction.atomic
def mark_paid(booking_id, razorpay_payment_id, order_id, *, source, signature_verified=False):
    """Idempotent: safe to call from both client verification and webhooks."""
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    payment = Payment.objects.select_for_update().get(booking=booking, razorpay_order_id=order_id)
    if booking.status in (Booking.Status.PAID, Booking.Status.REFUND_DUE):
        return booking
    if payment.amount_paise != int(booking.total * 100):
        raise BookingError("Amount mismatch.", "amount_mismatch")

    payment.razorpay_payment_id = razorpay_payment_id
    payment.status = Payment.Status.CAPTURED
    payment.signature_verified = payment.signature_verified or signature_verified
    payment.save()

    tt = TicketType.objects.select_for_update().get(pk=booking.ticket_type_id)
    now = timezone.now()
    hold_valid = booking.status == Booking.Status.PENDING and booking.expires_at > now
    if not hold_valid and tt.sold_or_held(now) + booking.quantity > tt.total_inventory:
        # Paid after the hold lapsed and inventory is gone: never issue tickets, flag for refund.
        booking.status = Booking.Status.REFUND_DUE
        booking.paid_at = timezone.now()
        booking.save(update_fields=["status", "paid_at"])
        AuditLog.log("booking.refund_due", target=booking.reference, source=source)
        return booking

    booking.status = Booking.Status.PAID
    booking.paid_at = timezone.now()
    booking.save(update_fields=["status", "paid_at"])
    Ticket.objects.bulk_create([Ticket(booking=booking) for _ in range(booking.quantity)])
    AuditLog.log("booking.paid", target=booking.reference, source=source)
    return booking


def mark_failed(order_id, payment_id=None):
    payment = Payment.objects.filter(razorpay_order_id=order_id).select_related("booking").first()
    if payment and payment.booking.status == Booking.Status.PENDING and payment.status != Payment.Status.CAPTURED:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
        # Booking stays PENDING until expiry so the customer can retry the same order.
        AuditLog.log("payment.failed", target=payment.booking.reference)


# ---- QR / check-in ----

def qr_payload(ticket: Ticket) -> str:
    return signing.dumps({"t": ticket.ticket_id}, salt=settings.TICKET_SIGNING_SALT, compress=True)


def qr_png(ticket: Ticket) -> bytes:
    img = qrcode.make(qr_payload(ticket), box_size=8, border=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@transaction.atomic
def check_in(code: str, staff_user, ip=None):
    try:
        data = signing.loads(code, salt=settings.TICKET_SIGNING_SALT)
    except signing.BadSignature:
        AuditLog.log("checkin.invalid", actor=staff_user, ip=ip)
        raise BookingError("Invalid ticket.", "invalid_ticket")
    ticket = (Ticket.objects.select_for_update().select_related("booking").filter(ticket_id=data["t"]).first())
    if ticket is None or ticket.booking.status != Booking.Status.PAID or ticket.status == Ticket.Status.VOID:
        raise BookingError("Invalid ticket.", "invalid_ticket")
    if ticket.status == Ticket.Status.CHECKED_IN:
        AuditLog.log("checkin.duplicate", actor=staff_user, target=ticket.ticket_id, ip=ip)
        raise BookingError(f"Already checked in at {ticket.checked_in_at:%H:%M}.", "already_checked_in")
    ticket.status = Ticket.Status.CHECKED_IN
    ticket.checked_in_at = timezone.now()
    ticket.checked_in_by = staff_user
    ticket.save()
    AuditLog.log("checkin.ok", actor=staff_user, target=ticket.ticket_id, ip=ip)
    return ticket
