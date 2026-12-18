import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from bookings import services
from bookings.models import Booking, Payment, Ticket, WebhookEvent
from events.models import Event, TicketType

KEY_SECRET = "test_key_secret"
HOOK_SECRET = "test_hook_secret"
_order_counter = iter(range(1, 10_000))


def fake_create_order(amount, receipt):
    return {"id": f"order_{next(_order_counter)}", "amount": amount}


def sig(order_id, payment_id):
    return hmac.new(KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@override_settings(RAZORPAY_KEY_ID="rzp_test_x", RAZORPAY_KEY_SECRET=KEY_SECRET,
                   RAZORPAY_WEBHOOK_SECRET=HOOK_SECRET,
                   REST_FRAMEWORK={**__import__("django.conf").conf.settings.REST_FRAMEWORK,
                                   "DEFAULT_THROTTLE_CLASSES": []})
class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.event = Event.objects.create(name="E", slug="e", start_at=timezone.now() + timedelta(days=5),
                                          is_published=True, tax_percent=Decimal("18"))
        self.tt = TicketType.objects.create(event=self.event, name="GA", price=Decimal("699"),
                                            total_inventory=5, max_per_booking=4)
        self.client = APIClient()
        p = mock.patch("bookings.gateway.create_order", side_effect=fake_create_order)
        p.start()
        self.addCleanup(p.stop)

    def book(self, qty=1, **over):
        data = {"ticket_type": self.tt.id, "quantity": qty, "name": "Asha", "phone": "9876543210",
                "email": "a@example.com", "accept_terms": True, **over}
        return self.client.post("/api/v1/bookings/", data, format="json")

    def pay(self, resp):
        d = resp.json()
        oid = d["razorpay"]["order_id"]
        pid = f"pay_{oid}"
        return self.client.post(f"/api/v1/bookings/{d['reference']}/verify-payment/", {
            "access_token": d["access_token"], "razorpay_order_id": oid,
            "razorpay_payment_id": pid, "razorpay_signature": sig(oid, pid)}, format="json")


class BookingTests(Base):
    def test_price_is_computed_server_side(self):
        r = self.book(2, total=1)  # extra client field ignored
        self.assertEqual(r.status_code, 201)
        b = Booking.objects.get()
        self.assertEqual(b.subtotal, Decimal("1398.00"))
        self.assertEqual(b.tax, Decimal("251.64"))
        self.assertEqual(Decimal(r.json()["amount"]), b.total)
        self.assertEqual(Payment.objects.get().amount_paise, int(b.total * 100))

    def test_terms_required(self):
        self.assertEqual(self.book(accept_terms=False).status_code, 400)

    def test_quantity_limits(self):
        self.assertEqual(self.book(5).status_code, 400)

    def test_invalid_phone(self):
        self.assertEqual(self.book(phone="abc").status_code, 400)

    def test_unpublished_not_on_sale(self):
        self.event.is_published = False
        self.event.save()
        self.assertEqual(self.book().status_code, 400)

    def test_no_tickets_before_payment(self):
        r = self.book()
        d = r.json()
        detail = self.client.get(f"/api/v1/bookings/{d['reference']}/?token={d['access_token']}").json()
        self.assertEqual(detail["status"], "pending")
        self.assertEqual(detail["tickets"], [])
        self.assertEqual(Ticket.objects.count(), 0)

    def test_idempotency_key_prevents_duplicate(self):
        h = {"HTTP_IDEMPOTENCY_KEY": "abc123"}
        data = {"ticket_type": self.tt.id, "quantity": 1, "name": "A", "phone": "9876543210",
                "email": "a@example.com", "accept_terms": True}
        r1 = self.client.post("/api/v1/bookings/", data, format="json", **h)
        r2 = self.client.post("/api/v1/bookings/", data, format="json", **h)
        self.assertEqual(r1.json()["reference"], r2.json()["reference"])
        self.assertEqual(Booking.objects.count(), 1)


class InventoryTests(Base):
    def test_cannot_oversell(self):
        self.assertEqual(self.book(4).status_code, 201)
        self.assertEqual(self.book(2).status_code, 409)
        self.assertEqual(self.book(1).status_code, 201)
        self.assertEqual(self.tt.available(), 0)

    def test_expired_hold_releases_inventory(self):
        self.book(4)
        Booking.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.tt.available(), 5)  # lapsed hold no longer counts
        self.assertEqual(services.expire_stale_bookings(), 1)
        self.assertEqual(Booking.objects.get().status, "expired")

    def test_paid_booking_keeps_inventory(self):
        self.pay(self.book(3))
        self.assertEqual(self.tt.available(), 2)

    def test_late_payment_when_sold_out_flags_refund_not_tickets(self):
        r = self.book(4)
        d = r.json()
        Booking.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        services.expire_stale_bookings()
        self.pay(self.book(4))  # someone else buys it
        late = self.client.post(f"/api/v1/bookings/{d['reference']}/verify-payment/", {
            "access_token": d["access_token"], "razorpay_order_id": d["razorpay"]["order_id"],
            "razorpay_payment_id": "pay_late", "razorpay_signature": sig(d["razorpay"]["order_id"], "pay_late")},
            format="json")
        self.assertEqual(late.json()["status"], "refund_due")
        self.assertEqual(late.json()["tickets"], [])
        self.assertEqual(Ticket.objects.count(), 4)


class PaymentTests(Base):
    def test_valid_signature_confirms_and_issues_tickets(self):
        r = self.pay(self.book(2))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "paid")
        self.assertEqual(len(r.json()["tickets"]), 2)

    def test_verify_is_idempotent(self):
        resp = self.book(2)
        self.pay(resp)
        self.pay(resp)
        self.assertEqual(Ticket.objects.count(), 2)

    def test_bad_signature_rejected(self):
        d = self.book().json()
        r = self.client.post(f"/api/v1/bookings/{d['reference']}/verify-payment/", {
            "access_token": d["access_token"], "razorpay_order_id": d["razorpay"]["order_id"],
            "razorpay_payment_id": "pay_1", "razorpay_signature": "deadbeef"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Booking.objects.get().status, "pending")
        self.assertEqual(Ticket.objects.count(), 0)

    def test_wrong_token_is_404_idor(self):
        d = self.book().json()
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/?token=wrong")
        self.assertEqual(r.status_code, 404)
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/")
        self.assertEqual(r.status_code, 404)

    def _hook(self, event_id, event_type, order_id, amount, payment_id="pay_w1", secret=HOOK_SECRET):
        body = json.dumps({"event": event_type, "payload": {"payment": {"entity": {
            "id": payment_id, "order_id": order_id, "amount": amount}}}}).encode()
        s = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return self.client.post("/api/v1/payments/razorpay/webhook/", data=body, content_type="application/json",
                                HTTP_X_RAZORPAY_SIGNATURE=s, HTTP_X_RAZORPAY_EVENT_ID=event_id)

    def test_webhook_confirms_payment(self):
        d = self.book().json()
        r = self._hook("evt_1", "payment.captured", d["razorpay"]["order_id"], d["razorpay"]["amount_paise"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Booking.objects.get().status, "paid")

    def test_webhook_duplicate_is_idempotent(self):
        d = self.book().json()
        args = ("evt_1", "payment.captured", d["razorpay"]["order_id"], d["razorpay"]["amount_paise"])
        self._hook(*args)
        r = self._hook(*args)
        self.assertEqual(r.json()["status"], "duplicate_ignored")
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(WebhookEvent.objects.count(), 1)

    def test_webhook_bad_signature_rejected(self):
        d = self.book().json()
        r = self._hook("evt_2", "payment.captured", d["razorpay"]["order_id"],
                       d["razorpay"]["amount_paise"], secret="wrong")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Booking.objects.get().status, "pending")

    def test_webhook_amount_mismatch_ignored(self):
        d = self.book().json()
        self._hook("evt_3", "payment.captured", d["razorpay"]["order_id"], 100)
        self.assertEqual(Booking.objects.get().status, "pending")


class QRAndAuthTests(Base):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.staff = User.objects.create_user("gate", password="pw-long-enough-1", is_staff=True)
        self.user = User.objects.create_user("cust", password="pw-long-enough-2")
        self.resp = self.pay(self.book(2)).json()
        self.ticket = Ticket.objects.first()
        self.code = services.qr_payload(self.ticket)

    def as_staff(self):
        c = APIClient()
        tok = c.post("/api/v1/auth/token/", {"username": "gate", "password": "pw-long-enough-1"}, format="json")
        c.credentials(HTTP_AUTHORIZATION=f"Token {tok.json()['token']}")
        return c

    def test_qr_png_requires_token(self):
        t = self.resp["tickets"][0]
        self.assertEqual(self.client.get(f"/api/v1/tickets/{t['ticket_id']}/qr.png").status_code, 404)
        r = self.client.get(f"/api/v1/tickets/{t['ticket_id']}/qr.png?token={Booking.objects.get().access_token}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")

    def test_checkin_success_then_duplicate_blocked(self):
        c = self.as_staff()
        self.assertEqual(c.post("/api/v1/checkin/", {"code": self.code}, format="json").status_code, 200)
        r = c.post("/api/v1/checkin/", {"code": self.code}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "already_checked_in")

    def test_forged_code_rejected(self):
        c = self.as_staff()
        r = c.post("/api/v1/checkin/", {"code": self.code[:-3] + "xxx"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(c.post("/api/v1/checkin/", {"code": "TKT-ABC"}, format="json").status_code, 400)

    def test_checkin_requires_staff(self):
        self.assertIn(self.client.post("/api/v1/checkin/", {"code": self.code}, format="json").status_code, (401, 403))
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post("/api/v1/checkin/", {"code": self.code}, format="json").status_code, 403)

    def test_token_endpoint_rejects_non_staff_and_bad_password(self):
        c = APIClient()
        self.assertEqual(c.post("/api/v1/auth/token/", {"username": "cust", "password": "pw-long-enough-2"},
                                format="json").status_code, 401)
        self.assertEqual(c.post("/api/v1/auth/token/", {"username": "gate", "password": "nope"},
                                format="json").status_code, 401)

    def test_dashboard_and_csv_admin_only(self):
        for url in ("/api/v1/admin-api/dashboard/", "/api/v1/admin-api/bookings.csv"):
            self.assertIn(self.client.get(url).status_code, (401, 403))
        c = self.as_staff()
        d = c.get("/api/v1/admin-api/dashboard/").json()
        self.assertEqual(d["paid_bookings"], 1)
        self.assertEqual(Decimal(str(d["revenue"])), Booking.objects.get().total)
        self.assertEqual(d["checkins"]["issued"], 2)
        csv = c.get("/api/v1/admin-api/bookings.csv")
        self.assertIn("GRK-", csv.content.decode())

    def test_csv_formula_injection_neutralised(self):
        Booking.objects.update(customer_name="=cmd()")
        out = self.as_staff().get("/api/v1/admin-api/bookings.csv").content.decode()
        self.assertIn("'=cmd()", out)


class PublicEventTests(Base):
    def test_event_endpoint_lists_availability(self):
        r = self.client.get("/api/v1/event/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["ticket_types"][0]["available"], 5)

    def test_unpublished_event_hidden(self):
        Event.objects.update(is_published=False)
        self.assertEqual(self.client.get("/api/v1/event/").status_code, 404)
