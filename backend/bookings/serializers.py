import re
import unicodedata

from rest_framework import serializers

from .models import Booking, Ticket

def _name_ok(v):
    return v[0].isalpha() and all(c.isalpha() or c in " .'-" or unicodedata.category(c) in ("Mn", "Mc") for c in v)


class CreateBookingSerializer(serializers.Serializer):
    ticket_type = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=50)
    # With guest login enabled the server takes phone/email from the verified account; these are then optional.
    name = serializers.CharField(max_length=120, trim_whitespace=True, required=False)
    phone = serializers.CharField(max_length=20, required=False)
    email = serializers.EmailField(required=False)
    accept_terms = serializers.BooleanField()

    def validate_name(self, v):
        v = re.sub(r"\s+", " ", v).strip()
        if len(v) < 2 or not _name_ok(v):
            raise serializers.ValidationError("Enter your full name using letters only (at least 2).")
        return v

    def validate_phone(self, v):
        from accounts.services import normalize_phone, AccountError
        try:
            return normalize_phone(re.sub(r"[\s-]", "", v))
        except AccountError:
            raise serializers.ValidationError("Enter a valid 10-digit Indian mobile number (starts with 6-9).")


class VerifyPaymentSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    razorpay_order_id = serializers.CharField()
    razorpay_payment_id = serializers.CharField()
    razorpay_signature = serializers.CharField()


class TicketSerializer(serializers.ModelSerializer):
    serial = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["ticket_id", "serial", "status"]

    def get_serial(self, obj):
        return obj.serial_label


class BookingSerializer(serializers.ModelSerializer):
    ticket_type = serializers.CharField(source="ticket_type.name")
    event = serializers.CharField(source="event.name")
    tickets = serializers.SerializerMethodField()
    qr_url = serializers.SerializerMethodField()
    admitted = serializers.SerializerMethodField()
    serials = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = ["reference", "channel", "payment_method", "event", "ticket_type", "quantity", "customer_name", "customer_email",
                  "subtotal", "tax", "fee", "total", "status", "expires_at", "paid_at", "qr_url", "admitted", "serials",
                  "tickets"]

    def get_qr_url(self, obj):
        if obj.status != Booking.Status.PAID:
            return None
        request = self.context["request"]
        return request.build_absolute_uri(f"/api/v1/bookings/{obj.reference}/qr.png?token={obj.access_token}")

    def get_serials(self, obj):
        from .services import serial_range

        return serial_range(list(obj.tickets.all())) if obj.status == Booking.Status.PAID else ""

    def get_admitted(self, obj):
        return obj.tickets.filter(status=Ticket.Status.CHECKED_IN).count()

    def get_tickets(self, obj):
        # Tickets are exposed only for verified-paid bookings.
        if obj.status != Booking.Status.PAID:
            return []
        return TicketSerializer(obj.tickets.order_by("serial", "id"), many=True, context=self.context).data
