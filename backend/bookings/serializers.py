import re

from rest_framework import serializers

from .models import Booking, Ticket

PHONE_RE = re.compile(r"^\+?[0-9]{10,13}$")


class CreateBookingSerializer(serializers.Serializer):
    ticket_type = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=50)
    name = serializers.CharField(max_length=120, trim_whitespace=True)
    phone = serializers.CharField(max_length=20)
    email = serializers.EmailField()
    accept_terms = serializers.BooleanField()

    def validate_phone(self, v):
        v = re.sub(r"[\s-]", "", v)
        if not PHONE_RE.match(v):
            raise serializers.ValidationError("Enter a valid mobile number.")
        return v


class VerifyPaymentSerializer(serializers.Serializer):
    access_token = serializers.CharField()
    razorpay_order_id = serializers.CharField()
    razorpay_payment_id = serializers.CharField()
    razorpay_signature = serializers.CharField()


class TicketSerializer(serializers.ModelSerializer):
    qr_url = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["ticket_id", "status", "qr_url"]

    def get_qr_url(self, obj):
        request = self.context["request"]
        token = obj.booking.access_token
        return request.build_absolute_uri(f"/api/v1/tickets/{obj.ticket_id}/qr.png?token={token}")


class BookingSerializer(serializers.ModelSerializer):
    ticket_type = serializers.CharField(source="ticket_type.name")
    event = serializers.CharField(source="event.name")
    tickets = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = ["reference", "event", "ticket_type", "quantity", "customer_name", "customer_email",
                  "subtotal", "tax", "fee", "total", "status", "expires_at", "paid_at", "tickets"]

    def get_tickets(self, obj):
        # Tickets are exposed only for verified-paid bookings.
        if obj.status != Booking.Status.PAID:
            return []
        return TicketSerializer(obj.tickets.all(), many=True, context=self.context).data
