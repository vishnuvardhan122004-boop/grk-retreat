import secrets
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from events.models import Event, TicketType


def new_reference():
    return "GRK-" + secrets.token_hex(4).upper()


def new_access_token():
    return secrets.token_urlsafe(24)


def new_ticket_id():
    return "TKT-" + uuid.uuid4().hex[:12].upper()


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending payment"
        PAID = "paid", "Paid"
        FAILED = "failed", "Payment failed"
        EXPIRED = "expired", "Expired"
        CANCELLED = "cancelled", "Cancelled"

    class Channel(models.TextChoices):
        ONLINE = "online", "Online"
        OFFLINE = "offline", "Offline (counter)"

    class Method(models.TextChoices):
        RAZORPAY = "razorpay", "Online (Razorpay)"
        CASH = "cash", "Cash"
        UPI = "upi", "UPI"

    reference = models.CharField(max_length=20, unique=True, default=new_reference, editable=False)
    channel = models.CharField(max_length=8, choices=Channel.choices, default=Channel.ONLINE, db_index=True)
    payment_method = models.CharField(max_length=10, choices=Method.choices, default=Method.RAZORPAY)
    sold_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="counter_sales")
    access_token = models.CharField(max_length=64, default=new_access_token, editable=False)
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="bookings")
    ticket_type = models.ForeignKey(TicketType, on_delete=models.PROTECT, related_name="bookings")
    customer = models.ForeignKey("accounts.Customer", null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="bookings")
    quantity = models.PositiveSmallIntegerField()
    customer_name = models.CharField(max_length=120)
    customer_phone = models.CharField(max_length=20)
    customer_email = models.EmailField(blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    tax = models.DecimalField(max_digits=10, decimal_places=2)
    fee = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    idempotency_key = models.CharField(max_length=64, null=True, blank=True, unique=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    upi_utr = models.CharField(max_length=20, null=True, blank=True, unique=True)
    upi_submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.reference


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="payments")
    razorpay_order_id = models.CharField(max_length=64, unique=True)
    razorpay_payment_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    amount_paise = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CREATED)
    signature_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.razorpay_order_id


class WebhookEvent(models.Model):
    """One row per Razorpay event id, so replays/duplicates are processed once."""

    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.event_type} {self.event_id}"


class Ticket(models.Model):
    class Status(models.TextChoices):
        VALID = "valid", "Valid"
        CHECKED_IN = "checked_in", "Checked in"
        VOID = "void", "Void"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="tickets")
    ticket_id = models.CharField(max_length=20, unique=True, default=new_ticket_id, editable=False)
    # Sequential guest number shown to customers/staff as A1, A2, A3...
    serial = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.VALID)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    @property
    def serial_label(self):
        from .serials import make_label
        return make_label(self.serial) if self.serial else self.ticket_id

    def __str__(self):
        return self.serial_label


class AuditLog(models.Model):
    action = models.CharField(max_length=60, db_index=True)
    actor = models.CharField(max_length=120, blank=True)
    target = models.CharField(max_length=120, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def log(cls, action, actor="", target="", ip=None, **detail):
        return cls.objects.create(action=action, actor=str(actor), target=target, ip_address=ip, detail=detail)
