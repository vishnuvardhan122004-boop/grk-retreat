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
from bookings.serials import make_label as L

KEY_SECRET = "test_key_secret"
HOOK_SECRET = "test_hook_secret"
_order_counter = iter(range(1, 10_000))


def fake_create_order(amount, receipt):
    return {"id": f"order_{next(_order_counter)}", "amount": amount}


def sig(order_id, payment_id):
    return hmac.new(KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@override_settings(RAZORPAY_KEY_ID="rzp_test_x", RAZORPAY_KEY_SECRET=KEY_SECRET,
                   RAZORPAY_WEBHOOK_SECRET=HOOK_SECRET, REQUIRE_CUSTOMER_LOGIN=False,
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
        self.order_payments = mock.patch("bookings.gateway.order_payments", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)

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

    def test_field_rules(self):
        for kw in ({"name": "A"}, {"name": "Asha123"}, {"name": "<b>x</b>"}, {"phone": "5876543210"},
                   {"phone": "98765"}, {"email": "not-an-email"}):
            self.assertEqual(self.book(**kw).status_code, 400, kw)
        self.assertEqual(self.book(name="Mary-Ann O'Neil Jr.", phone="+91 98765-43210").status_code, 201)

    def test_per_person_ticket_limit(self):
        ev = self.tt.event
        ev.max_tickets_per_person = 4
        ev.save()
        self.assertEqual(self.book(2).status_code, 201)
        r = self.book(3, email="other@example.com")  # same phone, different email
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "person_limit"))
        self.assertEqual(self.book(2).status_code, 201)
        fresh = {"phone": "9111111111", "email": "b@example.com"}
        ev.max_tickets_per_person = 0  # unlimited
        ev.save()
        self.assertEqual(self.book(1, **fresh).status_code, 201)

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
        data = {"ticket_type": self.tt.id, "quantity": 1, "name": "Asha", "phone": "9876543210",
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

    def test_late_payment_still_issues_tickets(self):
        r = self.book(4)
        d = r.json()
        Booking.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        services.expire_stale_bookings()
        self.pay(self.book(4))  # someone else buys it
        late = self.client.post(f"/api/v1/bookings/{d['reference']}/verify-payment/", {
            "access_token": d["access_token"], "razorpay_order_id": d["razorpay"]["order_id"],
            "razorpay_payment_id": "pay_late", "razorpay_signature": sig(d["razorpay"]["order_id"], "pay_late")},
            format="json")
        self.assertEqual(late.json()["status"], "paid")  # money was taken, so the guest gets tickets
        self.assertEqual(Ticket.objects.count(), 8)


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
        self.boss = User.objects.create_superuser("boss", password="pw-long-enough-3")
        self.user = User.objects.create_user("cust", password="pw-long-enough-2")
        self.resp = self.pay(self.book(3)).json()
        self.booking = Booking.objects.get()
        self.code = services.booking_qr_payload(self.booking)

    def login(self, name, pw):
        c = APIClient()
        tok = c.post("/api/v1/auth/token/", {"username": name, "password": pw}, format="json")
        c.credentials(HTTP_AUTHORIZATION=f"Token {tok.json()['token']}")
        return c

    def as_staff(self):
        return self.login("gate", "pw-long-enough-1")

    def as_boss(self):
        return self.login("boss", "pw-long-enough-3")

    def test_one_qr_per_booking_with_serials(self):
        self.assertEqual(len(self.resp["tickets"]), 3)
        self.assertEqual([t["serial"] for t in self.resp["tickets"]], [L(1), L(2), L(3)])
        self.assertEqual(self.resp["serials"], f"{L(1)}-{L(3)}")
        url = self.resp["qr_url"]
        self.assertEqual(self.client.get(url.split("testserver")[1].split("?")[0]).status_code, 404)  # no token
        r = self.client.get(url.split("testserver")[1])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")

    def test_booking_qr_hidden_until_paid(self):
        d = self.book().json()
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/qr.png?token={d['access_token']}")
        self.assertEqual(r.status_code, 404)

    def test_lookup_shows_guests_without_changing_anything(self):
        r = self.as_staff().post("/api/v1/checkin/lookup/", {"code": self.code}, format="json")
        self.assertEqual((r.json()["guests"], r.json()["admitted"], r.json()["remaining"]), (3, 0, 3))
        self.assertEqual(Ticket.objects.filter(status="checked_in").count(), 0)

    def test_partial_then_remaining_then_blocked(self):
        c = self.as_staff()
        r = c.post("/api/v1/checkin/", {"code": self.code, "admit": 2}, format="json")
        self.assertEqual((r.status_code, r.json()["admitted"], r.json()["remaining"]), (200, 2, 1))
        self.assertEqual(c.post("/api/v1/checkin/", {"code": self.code, "admit": 2}, format="json").status_code, 400)
        r = c.post("/api/v1/checkin/", {"code": self.code}, format="json")
        self.assertEqual((r.json()["just_admitted"], r.json()["remaining"]), (1, 0))
        r = c.post("/api/v1/checkin/", {"code": self.code}, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "already_checked_in")

    def test_checkin_default_admits_everyone(self):
        r = self.as_staff().post("/api/v1/checkin/", {"code": self.code}, format="json")
        self.assertEqual((r.json()["just_admitted"], r.json()["remaining"]), (3, 0))

    def test_invalid_counts_rejected(self):
        c = self.as_staff()
        for bad in (0, -1, 9, "x"):
            self.assertEqual(c.post("/api/v1/checkin/", {"code": self.code, "admit": bad}, format="json").status_code, 400)
        self.assertEqual(Ticket.objects.filter(status="checked_in").count(), 0)

    def test_legacy_single_ticket_code_still_works_once(self):
        c = self.as_staff()
        code = services.qr_payload(Ticket.objects.first())
        self.assertEqual(c.post("/api/v1/checkin/", {"code": code}, format="json").status_code, 200)
        self.assertEqual(c.post("/api/v1/checkin/", {"code": code}, format="json").status_code, 409)

    def test_forged_code_rejected(self):
        c = self.as_staff()
        self.assertEqual(c.post("/api/v1/checkin/", {"code": self.code[:-3] + "xxx"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/checkin/", {"code": "TKT-ABC"}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/checkin/lookup/", {"code": "nope"}, format="json").status_code, 400)

    def test_unpaid_booking_code_rejected(self):
        d = self.book().json()
        b = Booking.objects.get(reference=d["reference"])
        r = self.as_staff().post("/api/v1/checkin/", {"code": services.booking_qr_payload(b)}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_checkin_requires_staff(self):
        self.assertIn(self.client.post("/api/v1/checkin/", {"code": self.code}, format="json").status_code, (401, 403))
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post("/api/v1/checkin/", {"code": self.code}, format="json").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/checkin/lookup/", {"code": self.code}, format="json").status_code, 403)

    def test_token_endpoint_rejects_non_staff_and_bad_password(self):
        c = APIClient()
        self.assertEqual(c.post("/api/v1/auth/token/", {"username": "cust", "password": "pw-long-enough-2"},
                                format="json").status_code, 401)
        self.assertEqual(c.post("/api/v1/auth/token/", {"username": "gate", "password": "nope"},
                                format="json").status_code, 401)

    def test_admin_pages_are_superuser_only(self):
        urls = ("/api/v1/admin-api/dashboard/", "/api/v1/admin-api/bookings.csv", "/api/v1/admin-api/bookings/",
                "/api/v1/admin-api/activity/")
        for url in urls:
            self.assertIn(self.client.get(url).status_code, (401, 403))
            self.assertEqual(self.as_staff().get(url).status_code, 403)  # gate staff cannot see admin data
            self.assertEqual(self.as_boss().get(url).status_code, 200)

    def test_dashboard_numbers(self):
        self.as_staff().post("/api/v1/checkin/", {"code": self.code, "admit": 1}, format="json")
        d = self.as_boss().get("/api/v1/admin-api/dashboard/").json()
        self.assertEqual(d["paid_bookings"], 1)
        self.assertEqual(Decimal(str(d["revenue"])), self.booking.total)
        self.assertEqual((d["checkins"]["issued"], d["checkins"]["checked_in"]), (3, 1))
        self.assertIn("GRK-", self.as_boss().get("/api/v1/admin-api/bookings.csv").content.decode())

    def test_booking_list_search_and_activity_feed(self):
        self.as_staff().post("/api/v1/checkin/", {"code": self.code, "admit": 2}, format="json")
        c = self.as_boss()
        r = c.get("/api/v1/admin-api/bookings/?q=asha").json()
        self.assertEqual((r["count"], r["results"][0]["guests"], r["results"][0]["admitted"]), (1, 3, 2))
        self.assertEqual(c.get("/api/v1/admin-api/bookings/?q=zzz").json()["count"], 0)
        self.assertEqual(c.get("/api/v1/admin-api/bookings/?status=pending").json()["count"], 0)
        acts = [a["action"] for a in c.get("/api/v1/admin-api/activity/").json()]
        self.assertIn("checkin.ok", acts)
        self.assertIn("booking.paid", acts)
        self.assertTrue(c.get("/api/v1/admin-api/activity/?action=checkin").json())

    def test_csv_formula_injection_neutralised(self):
        Booking.objects.update(customer_name="=cmd()")
        out = self.as_boss().get("/api/v1/admin-api/bookings.csv").content.decode()
        self.assertIn("'=cmd()", out)


class PublicEventTests(Base):
    def test_event_endpoint_lists_availability(self):
        r = self.client.get("/api/v1/event/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["ticket_types"][0]["available"], 5)

    def test_unpublished_event_hidden(self):
        Event.objects.update(is_published=False)
        self.assertEqual(self.client.get("/api/v1/event/").status_code, 404)


class SerialFormatTests(TestCase):
    def test_label_shape_and_roundtrip(self):
        from .serials import make_label, parse_label
        lab = make_label(12)
        self.assertRegex(lab, r"^A\d{6}$")
        self.assertEqual((lab[1:3], lab[5:]), ("00", "12"))
        self.assertEqual(parse_label(lab), 12)
        self.assertEqual(parse_label(make_label(123456)), 123456)

    def test_fake_serials_rejected(self):
        from .serials import make_label, parse_label
        lab = make_label(12)
        fake = lab[:3] + str((int(lab[3]) + 1) % 10) + lab[4:]
        self.assertIsNone(parse_label(fake))
        self.assertIsNone(parse_label("A12"))
        self.assertIsNone(parse_label("junk"))


class SerialTests(Base):
    def test_serials_are_sequential_across_bookings(self):
        a = self.pay(self.book(2)).json()
        b = self.pay(self.book(1)).json()
        self.assertEqual(a["serials"], f"{L(1)}-{L(2)}")
        self.assertEqual(b["serials"], L(3))
        self.assertEqual([t["serial"] for t in b["tickets"]], [L(3)])

    def test_unpaid_has_no_serials(self):
        self.book(1)
        self.assertEqual(Ticket.objects.filter(serial__isnull=False).count(), 0)

    def test_search_by_serial_and_lookup_shows_range(self):
        User = get_user_model()
        User.objects.create_superuser("boss", password="pw-long-enough-3")
        User.objects.create_user("gate", password="pw-long-enough-1", is_staff=True)
        self.pay(self.book(1))
        b2 = self.pay(self.book(2)).json()
        c = APIClient()
        tok = c.post("/api/v1/auth/token/", {"username": "boss", "password": "pw-long-enough-3"}, format="json").json()["token"]
        c.credentials(HTTP_AUTHORIZATION=f"Token {tok}")
        r = c.get(f"/api/v1/admin-api/bookings/?q={L(3)}").json()
        self.assertEqual((r["count"], r["results"][0]["serials"]), (1, f"{L(2)}-{L(3)}"))
        g = APIClient()
        t = g.post("/api/v1/auth/token/", {"username": "gate", "password": "pw-long-enough-1"}, format="json").json()["token"]
        g.credentials(HTTP_AUTHORIZATION=f"Token {t}")
        code = services.booking_qr_payload(Booking.objects.get(reference=b2["reference"]))
        self.assertEqual(g.post("/api/v1/checkin/lookup/", {"code": code}, format="json").json()["serials"], f"{L(2)}-{L(3)}")


class ContentAdminTests(Base):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        User.objects.create_superuser("boss", password="pw-long-enough-3")
        User.objects.create_user("gate", password="pw-long-enough-1", is_staff=True)
        self.boss = self.login("boss", "pw-long-enough-3")

    def login(self, u, p):
        c = APIClient()
        tok = c.post("/api/v1/auth/token/", {"username": u, "password": p}, format="json").json()["token"]
        c.credentials(HTTP_AUTHORIZATION=f"Token {tok}")
        return c

    def test_only_superuser_can_edit(self):
        gate = self.login("gate", "pw-long-enough-1")
        for url in ("/api/v1/admin-api/event/", "/api/v1/admin-api/content/tickets/", "/api/v1/admin-api/content/images/"):
            self.assertIn(self.client.get(url).status_code, (401, 403))
            self.assertEqual(gate.get(url).status_code, 403)
            self.assertEqual(self.boss.get(url).status_code, 200)
        self.assertEqual(gate.patch("/api/v1/admin-api/event/", {"name": "X"}, format="json").status_code, 403)

    def test_edit_event_details_shows_on_public_site(self):
        r = self.boss.patch("/api/v1/admin-api/event/", {"contact_phone": "+91 99999 11111",
                            "instagram_url": "https://instagram.com/grk", "venue_address": "Somewhere"}, format="json")
        self.assertEqual(r.status_code, 200)
        pub = self.client.get("/api/v1/event/").json()
        self.assertEqual((pub["contact_phone"], pub["venue_address"]), ("+91 99999 11111", "Somewhere"))

    def test_edit_ticket_price_and_stock(self):
        r = self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"price": "799", "total_inventory": 50}, format="json")
        self.assertEqual(r.status_code, 200)
        pub = self.client.get("/api/v1/event/").json()["ticket_types"][0]
        self.assertEqual((pub["price"], pub["available"]), ("799.00", 50))

    def test_cannot_reduce_stock_below_sold(self):
        self.pay(self.book(3))
        r = self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"total_inventory": 2}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"total_inventory": 3}, format="json").status_code, 200)

    def test_new_price_applies_to_new_bookings_only(self):
        self.book(1)
        self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"price": "1000"}, format="json")
        self.book(1)
        self.assertEqual(sorted(b.unit_price for b in Booking.objects.all()), [Decimal("699.00"), Decimal("1000.00")])

    def test_cannot_delete_ticket_with_bookings_but_can_hide(self):
        self.book(1)
        self.assertEqual(self.boss.delete(f"/api/v1/admin-api/content/tickets/{self.tt.id}/").status_code, 409)
        self.assertEqual(self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(self.book(1).status_code, 400)

    def test_image_upload_reorder_hide_delete(self):
        import io
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (20, 20), "red").save(buf, "PNG")
        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()):
            f = SimpleUploadedFile("a.png", buf.getvalue(), content_type="image/png")
            r = self.boss.post("/api/v1/admin-api/content/images/", {"image": f, "placement": "hero", "order": 1}, format="multipart")
            self.assertEqual(r.status_code, 201, r.content)
            iid = r.json()["id"]
            self.assertEqual(len(self.client.get("/api/v1/event/").json()["images"]), 1)
            self.boss.patch(f"/api/v1/admin-api/content/images/{iid}/", {"is_active": False}, format="json")
            self.assertEqual(len(self.client.get("/api/v1/event/").json()["images"]), 0)
            bad = SimpleUploadedFile("a.txt", b"hello", content_type="text/plain")
            self.assertEqual(self.boss.post("/api/v1/admin-api/content/images/", {"image": bad}, format="multipart").status_code, 400)
            self.assertEqual(self.boss.delete(f"/api/v1/admin-api/content/images/{iid}/").status_code, 204)

    def test_programme_faq_rules_crud_and_audit(self):
        for name, body in (("faqs", {"question": "Q?", "answer": "A."}), ("rules", {"title": "T", "body": "B"}),
                           ("programme", {"title": "DJ", "start_time": "20:00"}), ("inclusions", {"kind": "standard", "text": "Food"}),
                           ("experiences", {"title": "Fire"})):
            r = self.boss.post(f"/api/v1/admin-api/content/{name}/", body, format="json")
            self.assertEqual(r.status_code, 201, (name, r.content))
            self.assertEqual(self.boss.patch(f"/api/v1/admin-api/content/{name}/{r.json()['id']}/", {"order": 5}, format="json").status_code, 200)
        acts = [a["action"] for a in self.boss.get("/api/v1/admin-api/activity/?action=admin").json()]
        self.assertIn("admin.faqs.create", acts)
        self.assertIn("admin.rules.update", acts)


class SeniorReviewTests(Base):
    def test_lost_callback_is_recovered_by_reconciliation(self):
        d = self.book(2).json()
        self.order_payments.return_value = [{"id": "pay_lost", "status": "captured", "amount": d["razorpay"]["amount_paise"]}]
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/?token={d['access_token']}").json()
        self.assertEqual((r["status"], len(r["tickets"])), ("paid", 2))
        self.assertEqual(Payment.objects.get().razorpay_payment_id, "pay_lost")

    def test_reconcile_ignores_wrong_amount_and_uncaptured(self):
        d = self.book(1).json()
        self.order_payments.return_value = [{"id": "p1", "status": "captured", "amount": 100},
                                             {"id": "p2", "status": "failed", "amount": d["razorpay"]["amount_paise"]}]
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/?token={d['access_token']}").json()
        self.assertEqual((r["status"], r["tickets"]), ("pending", []))

    def test_gateway_down_during_reconcile_is_harmless(self):
        d = self.book(1).json()
        self.order_payments.side_effect = RuntimeError("down")
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/?token={d['access_token']}")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "pending"))

    def test_expiry_job_reconciles_before_expiring(self):
        d = self.book(1).json()
        Booking.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.order_payments.return_value = [{"id": "pay_x", "status": "captured", "amount": d["razorpay"]["amount_paise"]}]
        services.expire_stale_bookings()
        self.assertEqual(Booking.objects.get().status, "paid")

    def test_gateway_failure_releases_hold(self):
        with mock.patch("bookings.gateway.create_order", side_effect=RuntimeError("razorpay down")):
            self.assertEqual(self.book(4).status_code, 400)
        self.assertEqual(Booking.objects.get().status, "cancelled")
        self.assertEqual(self.tt.available(), 5)

    def test_idempotency_key_reuse_with_different_payload_rejected(self):
        h = {"HTTP_IDEMPOTENCY_KEY": "k1"}
        base = {"ticket_type": self.tt.id, "quantity": 1, "name": "Asha", "phone": "9876543210", "email": "a@example.com", "accept_terms": True}
        self.assertEqual(self.client.post("/api/v1/bookings/", base, format="json", **h).status_code, 201)
        self.assertEqual(self.client.post("/api/v1/bookings/", {**base, "quantity": 2}, format="json", **h).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/bookings/", base, format="json", HTTP_IDEMPOTENCY_KEY="x" * 100).status_code, 400)

    def test_cap_on_open_holds_per_phone(self):
        self.tt.total_inventory = 50
        self.tt.save()
        for _ in range(3):
            self.assertEqual(self.book(1).status_code, 201)
        r = self.book(1)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "too_many_holds"))
        self.assertEqual(self.book(1, phone="9111111111", email="b@example.com").status_code, 201)

    def test_staff_token_expires(self):
        from rest_framework.authtoken.models import Token
        User = get_user_model()
        User.objects.create_user("gate", password="pw-long-enough-1", is_staff=True)
        c = APIClient()
        tok = c.post("/api/v1/auth/token/", {"username": "gate", "password": "pw-long-enough-1"}, format="json").json()["token"]
        Token.objects.update(created=timezone.now() - timedelta(hours=17))
        c.credentials(HTTP_AUTHORIZATION=f"Token {tok}")
        self.assertEqual(c.post("/api/v1/checkin/lookup/", {"code": "x"}, format="json").status_code, 401)
        fresh = APIClient().post("/api/v1/auth/token/", {"username": "gate", "password": "pw-long-enough-1"}, format="json")
        self.assertEqual(fresh.status_code, 200)

    def test_health_endpoint(self):
        r = self.client.get("/healthz")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "ok"))

    def test_large_uploads_are_downscaled(self):
        import io
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from events.models import EventImage
        buf = io.BytesIO()
        Image.new("RGB", (4000, 3000), "blue").save(buf, "PNG")
        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()):
            im = EventImage.objects.create(event=self.event, image=SimpleUploadedFile("big.png", buf.getvalue(), content_type="image/png"))
            out = Image.open(im.image.path)
            self.assertLessEqual(max(out.size), 1920)
            self.assertTrue(im.image.name.endswith(".jpg"))


@override_settings(REQUIRE_CUSTOMER_LOGIN=True, REQUIRE_PHONE_VERIFICATION=True,
                   GOOGLE_CLIENT_ID="test-client.apps.googleusercontent.com", SMS_BACKEND="console")
class AccountTests(Base):
    def google(self, sub="g-1", email="Guest@Example.com", name="Guest One"):
        info = {"sub": sub, "email": email, "name": name, "email_verified": True, "iss": "accounts.google.com"}
        with mock.patch("accounts.services.verify_google_credential", return_value=info):
            r = APIClient().post("/api/v1/auth/google/", {"credential": "x"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['session']}")
        return c

    def otp(self, c, phone="9876543210"):
        with mock.patch("accounts.sms.send_otp_sms") as send:
            r = c.post("/api/v1/auth/phone/send/", {"phone": phone}, format="json")
        return r, (send.call_args[0][1] if send.called else None)

    def verified(self, **kw):
        c = self.google(**kw)
        r, code = self.otp(c)
        self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": code}, format="json").status_code, 200)
        return c

    def test_config_exposes_only_public_values(self):
        r = APIClient().get("/api/v1/auth/config/").json()
        self.assertEqual(r, {"login_required": True, "google_client_id": "test-client.apps.googleusercontent.com",
                             "google_enabled": True, "phone_verification": True})

    def test_google_login_creates_customer_and_normalises_email(self):
        from accounts.models import Customer
        c = self.google()
        me = c.get("/api/v1/auth/me/").json()
        self.assertEqual((me["email"], me["name"], me["phone_verified"]), ("guest@example.com", "Guest One", False))
        self.google()  # second login reuses the same customer
        self.assertEqual(Customer.objects.count(), 1)

    def test_invalid_google_credential_rejected(self):
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("bad aud")):
            r = APIClient().post("/api/v1/auth/google/", {"credential": "forged"}, format="json")
        self.assertEqual(r.status_code, 401)

    def test_unverified_google_email_rejected(self):
        info = {"sub": "z", "email": "a@b.com", "email_verified": False, "iss": "accounts.google.com"}
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", return_value=info):
            self.assertEqual(APIClient().post("/api/v1/auth/google/", {"credential": "x"}, format="json").status_code, 401)

    def test_bad_session_token_rejected(self):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        self.assertEqual(c.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(APIClient().post("/api/v1/auth/phone/send/", {"phone": "9876543210"}, format="json").status_code, 401)

    def test_otp_happy_path_and_phone_formats(self):
        c = self.google()
        r, code = self.otp(c, "+91 98765-43210")
        self.assertEqual(r.status_code, 200)
        self.assertRegex(code, r"^\d{6}$")
        v = c.post("/api/v1/auth/phone/verify/", {"phone": "09876543210", "code": code}, format="json").json()
        self.assertEqual((v["phone"], v["phone_verified"]), ("9876543210", True))

    def test_invalid_phone_rejected_without_sms(self):
        c = self.google()
        r, code = self.otp(c, "12345")
        self.assertEqual((r.status_code, code), (400, None))
        self.assertEqual(self.otp(c, "5876543210")[0].status_code, 400)  # Indian mobiles start 6-9

    def test_wrong_code_then_lockout_after_five_attempts(self):
        c = self.google()
        r, code = self.otp(c)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": wrong}, format="json").status_code, 400)
        r = c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": code}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (429, "too_many_attempts"))
        self.assertFalse(c.get("/api/v1/auth/me/").json()["phone_verified"])

    def test_expired_code_rejected(self):
        from accounts.models import PhoneOTP
        c = self.google()
        r, code = self.otp(c)
        PhoneOTP.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": code}, format="json").status_code, 400)

    def test_code_cannot_be_reused_or_used_for_another_number(self):
        c = self.google()
        r, code = self.otp(c)
        self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9111111111", "code": code}, format="json").status_code, 400)
        self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": code}, format="json").status_code, 200)
        self.assertEqual(c.post("/api/v1/auth/phone/verify/", {"phone": "9876543210", "code": code}, format="json").status_code, 400)

    def test_resend_cooldown_and_hourly_cap_protect_sms_budget(self):
        from accounts.models import PhoneOTP
        c = self.google()
        self.assertEqual(self.otp(c)[0].status_code, 200)
        r, _ = self.otp(c)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (429, "too_soon"))
        for _ in range(2):
            PhoneOTP.objects.update(created_at=timezone.now() - timedelta(minutes=2))
            self.assertEqual(self.otp(c)[0].status_code, 200)
        PhoneOTP.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        r, _ = self.otp(c)
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (429, "phone_limit"))

    def test_failed_sms_send_does_not_burn_limits(self):
        from accounts import sms
        from accounts.models import PhoneOTP
        c = self.google()
        with mock.patch("accounts.sms.send_otp_sms", side_effect=sms.SMSError("down")):
            r = c.post("/api/v1/auth/phone/send/", {"phone": "9876543210"}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(PhoneOTP.objects.count(), 0)

    def test_otp_is_stored_hashed(self):
        from accounts.models import PhoneOTP
        c = self.google()
        _, code = self.otp(c)
        self.assertNotIn(code, PhoneOTP.objects.get().code_hash)

    def test_booking_requires_login_then_verified_phone(self):
        payload = {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}
        self.assertEqual(APIClient().post("/api/v1/bookings/", payload, format="json").status_code, 401)
        c = self.google()
        r = c.post("/api/v1/bookings/", payload, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "phone_not_verified"))

    def test_booking_uses_verified_identity_not_request_body(self):
        c = self.verified()
        r = c.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 2, "accept_terms": True,
                                          "phone": "9000000000", "email": "attacker@evil.com", "name": "Asha"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        b = Booking.objects.get()
        self.assertEqual((b.customer_phone, b.customer_email, b.customer_name, b.customer.email),
                         ("9876543210", "guest@example.com", "Asha", "guest@example.com"))

    def test_my_bookings_shows_only_own_paid_bookings(self):
        a = self.verified(sub="a", email="a@example.com")
        r = a.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 2, "accept_terms": True}, format="json")
        self.assertEqual(a.get("/api/v1/me/bookings/").json(), [])  # unpaid not listed
        self.pay(r)
        mine = a.get("/api/v1/me/bookings/").json()
        self.assertEqual((len(mine), mine[0]["serials"], mine[0]["quantity"]), (1, f"{L(1)}-{L(2)}", 2))
        # token from the list opens the normal ticket page
        d = self.client.get(f"/api/v1/bookings/{mine[0]['reference']}/?token={mine[0]['access_token']}").json()
        self.assertEqual(d["status"], "paid")
        b = self.google(sub="b", email="b@example.com")
        self.assertEqual(b.get("/api/v1/me/bookings/").json(), [])
        self.assertEqual(APIClient().get("/api/v1/me/bookings/").status_code, 401)

    def test_staff_token_cannot_act_as_customer_and_vice_versa(self):
        User = get_user_model()
        User.objects.create_superuser("boss", password="pw-long-enough-3")
        c = self.verified()
        self.assertIn(c.get("/api/v1/admin-api/dashboard/").status_code, (401, 403))
        s = APIClient()
        tok = s.post("/api/v1/auth/token/", {"username": "boss", "password": "pw-long-enough-3"}, format="json").json()["token"]
        s.credentials(HTTP_AUTHORIZATION=f"Token {tok}")
        self.assertEqual(s.get("/api/v1/me/bookings/").status_code, 401)

    def test_login_not_enforced_until_configured(self):
        with override_settings(REQUIRE_CUSTOMER_LOGIN=False):
            self.assertEqual(self.book(1).status_code, 201)


@override_settings(REQUIRE_CUSTOMER_LOGIN=True, REQUIRE_PHONE_VERIFICATION=False,
                   GOOGLE_CLIENT_ID="test-client.apps.googleusercontent.com")
class GoogleOnlyTests(AccountTests):
    """Google sign-in required, no SMS key yet: guests type their number (unverified)."""

    test_booking_requires_login_then_verified_phone = None  # SMS-mode behaviour; covered in AccountTests
    test_config_exposes_only_public_values = None

    def test_config_reports_no_phone_verification(self):
        r = APIClient().get("/api/v1/auth/config/").json()
        self.assertEqual((r["login_required"], r["phone_verification"]), (True, False))

    def test_must_sign_in_but_no_sms_needed(self):
        payload = {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}
        self.assertEqual(APIClient().post("/api/v1/bookings/", payload, format="json").status_code, 401)
        c = self.google()
        r = c.post("/api/v1/bookings/", payload, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "phone_missing"))
        me = c.patch("/api/v1/auth/me/", {"phone": "+91 98765 43210"}, format="json").json()
        self.assertEqual((me["phone"], me["phone_verified"]), ("9876543210", False))
        r = c.post("/api/v1/bookings/", payload, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        b = Booking.objects.get()
        self.assertEqual((b.customer_phone, b.customer_email), ("9876543210", "guest@example.com"))

    def test_invalid_phone_rejected_on_profile(self):
        c = self.google()
        self.assertEqual(c.patch("/api/v1/auth/me/", {"phone": "123"}, format="json").status_code, 400)

    def test_phone_cannot_be_set_directly_when_sms_verification_on(self):
        with override_settings(REQUIRE_PHONE_VERIFICATION=True):
            c = self.google()
            self.assertEqual(c.patch("/api/v1/auth/me/", {"phone": "9876543210"}, format="json").status_code, 403)


@override_settings(REQUIRE_CUSTOMER_LOGIN=False, REQUIRE_PHONE_VERIFICATION=False,
                   GOOGLE_CLIENT_ID="test-client.apps.googleusercontent.com")
class BothOptionsTests(Base):
    """Guests may sign in with Google OR just type their details; both can find tickets later."""

    def test_config_says_google_optional(self):
        r = APIClient().get("/api/v1/auth/config/").json()
        self.assertEqual((r["login_required"], r["google_enabled"]), (False, True))

    def test_typed_details_booking_works_without_login(self):
        self.assertEqual(self.book(1).status_code, 201)

    def test_typed_details_still_validated(self):
        r = self.client.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "missing_details"))

    def test_google_user_booking_uses_account_identity(self):
        info = {"sub": "g1", "email": "G@Example.com", "name": "G", "email_verified": True, "iss": "accounts.google.com"}
        with mock.patch("accounts.services.verify_google_credential", return_value=info):
            s = APIClient().post("/api/v1/auth/google/", {"credential": "x"}, format="json").json()["session"]
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {s}")
        c.patch("/api/v1/auth/me/", {"phone": "9876543210"}, format="json")
        r = c.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True,
                                          "email": "spoof@evil.com", "phone": "9000000000", "name": "Zed"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        b = Booking.objects.get()
        self.assertEqual((b.customer_email, b.customer_phone), ("g@example.com", "9876543210"))

    def test_find_needs_both_email_and_phone(self):
        self.pay(self.book(2))
        ok = self.client.post("/api/v1/bookings/find/", {"email": "A@Example.com", "phone": "+91 98765 43210"}, format="json")
        r = ok.json()
        self.assertEqual((ok.status_code, len(r), r[0]["serials"], r[0]["quantity"]), (200, 1, f"{L(1)}-{L(2)}", 2))
        d = self.client.get(f"/api/v1/bookings/{r[0]['reference']}/?token={r[0]['access_token']}").json()
        self.assertEqual(d["status"], "paid")
        for bad in ({"email": "a@example.com", "phone": "9000000000"}, {"email": "other@example.com", "phone": "9876543210"},
                    {"email": "a@example.com"}, {"phone": "9876543210"}, {}):
            self.assertEqual(self.client.post("/api/v1/bookings/find/", bad, format="json").json(), [])

    def test_unpaid_not_listed_and_lookup_throttled(self):
        from rest_framework.throttling import ScopedRateThrottle
        self.book(1)
        with mock.patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"find": "3/min"}):
            codes = [self.client.post("/api/v1/bookings/find/", {"email": "a@example.com", "phone": "9876543210"},
                                      format="json") for _ in range(5)]
        self.assertEqual(codes[0].json(), [])
        self.assertIn(429, [c.status_code for c in codes])


class AdminBookingActionTests(ContentAdminTests):
    def act(self, ref, action, client=None):
        return (client or self.boss).post(f"/api/v1/admin-api/bookings/{ref}/{action}/", {}, format="json")

    def test_confirm_pending_issues_tickets_and_cancel_frees_stock(self):
        ref = self.book(2).json()["reference"]
        self.assertEqual(self.act(ref, "confirm").json()["status"], "paid")
        b = Booking.objects.get(reference=ref)
        self.assertEqual(b.tickets.filter(status="valid").count(), 2)
        self.assertEqual(self.act(ref, "confirm").status_code, 400)  # already paid
        self.assertEqual(self.act(ref, "cancel").json()["status"], "cancelled")
        self.assertEqual(b.tickets.filter(status="void").count(), 2)
        self.assertEqual(self.tt.sold_or_held(), 0)
        self.assertEqual(self.act(ref, "confirm").status_code, 400)  # cancelled stays cancelled
        from .models import AuditLog
        self.assertTrue(AuditLog.objects.filter(action="booking.admin_cancelled", actor="boss").exists())

    def test_cannot_cancel_after_entry_and_needs_superuser(self):
        ref = self.book(1).json()["reference"]
        self.act(ref, "confirm")
        self.assertEqual(self.act(ref, "cancel", APIClient()).status_code, 401)
        Booking.objects.get(reference=ref).tickets.update(status="checked_in")
        self.assertEqual(self.act(ref, "cancel").status_code, 400)
        self.assertEqual(self.act("NOPE", "cancel").status_code, 404)


class AdminLoginLimitTests(Base):
    def test_admin_login_is_rate_limited(self):
        from django.core.cache import cache
        from django.http import HttpResponse
        from django.test import RequestFactory
        from config.health import AdminLoginLimitMiddleware
        cache.clear()
        mw = AdminLoginLimitMiddleware(lambda r: HttpResponse("ok"))
        codes = [mw(RequestFactory().post("/admin/login/")).status_code for _ in range(12)]
        self.assertEqual((codes[0], codes[-1]), (200, 429))
        cache.clear()
