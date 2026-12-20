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
from bookings.models import Booking, Ticket
from events.models import Event, TicketType
from bookings.serials import make_label as L

@override_settings(UPI_ID="test@bank", UPI_PAYEE_NAME="GRK Retreat",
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

    def guest(self, phone="9876543210", name="Asha", email="a@example.com", password="guest-pass-1"):
        """A logged-in API client for a registered guest (registers on first use)."""
        from accounts.models import Customer
        from accounts.services import issue_session
        c = Customer.objects.filter(phone=phone).first()
        if c is None:
            c = Customer(phone=phone, name=name, email=email)
            c.set_password(password)
            c.save()
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {issue_session(c)}")
        return api

    def book(self, qty=1, name="Asha", phone="9876543210", email="a@example.com", **over):
        data = {"ticket_type": self.tt.id, "quantity": qty, "accept_terms": True, **over}
        return self.guest(phone, name, email).post("/api/v1/bookings/", data, format="json")

    def pay(self, resp):
        """UPI is confirmed by the organiser: simulate the console Confirm button, return the booking detail."""
        d = resp.json()
        services.admin_confirm(d["reference"], "test")
        return self.client.get(f"/api/v1/bookings/{d['reference']}/?token={d['access_token']}")


class BookingTests(Base):
    def test_price_is_computed_server_side(self):
        r = self.book(2, total=1)  # extra client field ignored
        self.assertEqual(r.status_code, 201)
        b = Booking.objects.get()
        self.assertEqual(b.subtotal, Decimal("1398.00"))
        self.assertEqual(b.tax, Decimal("251.64"))
        self.assertEqual(Decimal(r.json()["amount"]), b.total)

    def test_terms_required(self):
        self.assertEqual(self.book(accept_terms=False).status_code, 400)

    def test_quantity_limits(self):
        self.assertEqual(self.book(5).status_code, 400)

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
        g = self.guest()
        r1 = g.post("/api/v1/bookings/", data, format="json", **h)
        r2 = g.post("/api/v1/bookings/", data, format="json", **h)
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


class PaymentTests(Base):
    def test_confirm_issues_tickets(self):
        r = self.pay(self.book(2))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "paid")
        self.assertEqual(len(r.json()["tickets"]), 2)

    def test_confirm_twice_is_safe(self):
        resp = self.book(2)
        self.pay(resp)
        with self.assertRaises(services.BookingError):
            self.pay(resp)  # confirming twice never issues extra tickets
        self.assertEqual(Ticket.objects.count(), 2)

    def test_wrong_token_is_404_idor(self):
        d = self.book().json()
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/?token=wrong")
        self.assertEqual(r.status_code, 404)
        r = self.client.get(f"/api/v1/bookings/{d['reference']}/")
        self.assertEqual(r.status_code, 404)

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

    def test_dashboard_ignores_lapsed_and_cancelled(self):
        from datetime import timedelta
        from django.utils import timezone
        lapsed = Booking.objects.get(reference=self.book().json()["reference"])
        live = Booking.objects.get(reference=self.book().json()["reference"])
        Booking.objects.filter(pk=lapsed.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        c = self.as_boss()
        d = c.get("/api/v1/admin-api/dashboard/").json()
        self.assertEqual(d["total_bookings"], 2)  # the paid one + the live hold, not the lapsed hold
        self.assertEqual((d["bookings_by_status"]["pending"], d["bookings_by_status"]["expired"]), (1, 1))
        lapsed.refresh_from_db()
        self.assertEqual(lapsed.status, "expired")
        self.assertEqual(c.post(f"/api/v1/admin-api/bookings/{self.booking.reference}/cancel/").status_code, 200)
        d = c.get("/api/v1/admin-api/dashboard/").json()
        self.assertEqual((d["paid_bookings"], d["checkins"]["issued"], d["total_bookings"]), (0, 0, 1))
        self.assertEqual(live.reference, c.get("/api/v1/admin-api/bookings/?status=pending").json()["results"][0]["reference"])

    def test_booking_list_search_and_activity_feed(self):
        self.as_staff().post("/api/v1/checkin/", {"code": self.code, "admit": 2}, format="json")
        c = self.as_boss()
        r = c.get("/api/v1/admin-api/bookings/?q=asha").json()
        self.assertEqual((r["count"], r["results"][0]["guests"], r["results"][0]["admitted"]), (1, 3, 2))
        self.assertEqual(c.get("/api/v1/admin-api/bookings/?q=zzz").json()["count"], 0)
        self.assertEqual(c.get("/api/v1/admin-api/bookings/?status=pending").json()["count"], 0)
        acts = [a["action"] for a in c.get("/api/v1/admin-api/activity/").json()]
        self.assertIn("checkin.ok", acts)
        self.assertIn("booking.admin_confirmed", acts)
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
    def test_idempotency_key_reuse_with_different_payload_rejected(self):
        h = {"HTTP_IDEMPOTENCY_KEY": "k1"}
        base = {"ticket_type": self.tt.id, "quantity": 1, "name": "Asha", "phone": "9876543210", "email": "a@example.com", "accept_terms": True}
        g = self.guest()
        self.assertEqual(g.post("/api/v1/bookings/", base, format="json", **h).status_code, 201)
        self.assertEqual(g.post("/api/v1/bookings/", {**base, "quantity": 2}, format="json", **h).status_code, 400)
        self.assertEqual(g.post("/api/v1/bookings/", base, format="json", HTTP_IDEMPOTENCY_KEY="x" * 100).status_code, 400)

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


class AccountTests(Base):
    REG = {"name": "Guest One", "phone": "98765 43210", "email": "Guest@Example.com", "password": "correct-horse-9"}

    def register(self, **over):
        return APIClient().post("/api/v1/auth/register/", {**self.REG, **over}, format="json")

    def login(self, phone="9876543210", password="correct-horse-9"):
        return APIClient().post("/api/v1/auth/login/", {"phone": phone, "password": password}, format="json")

    def authed(self, r):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['session']}")
        return c

    def test_register_normalises_and_logs_in(self):
        r = self.register()
        self.assertEqual(r.status_code, 201, r.content)
        me = self.authed(r).get("/api/v1/auth/me/").json()
        self.assertEqual((me["name"], me["phone"], me["email"]), ("Guest One", "9876543210", "guest@example.com"))

    def test_password_is_stored_hashed(self):
        from accounts.models import Customer
        self.register()
        c = Customer.objects.get()
        self.assertNotIn("correct-horse-9", c.password)
        self.assertTrue(c.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))

    def test_register_validation(self):
        self.assertEqual(self.register(phone="12345").status_code, 400)
        self.assertEqual(self.register(password="short1").status_code, 400)
        self.assertEqual(self.register(password="12345678901").status_code, 400)
        self.assertEqual(self.register(email="nope").status_code, 400)
        self.assertEqual(self.register(name="X1").status_code, 400)

    def test_duplicate_phone_rejected(self):
        self.assertEqual(self.register().status_code, 201)
        r = self.register(phone="+919876543210")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (409, "phone_taken"))

    def test_login_ok_and_wrong_password_same_message_as_unknown_number(self):
        self.register()
        self.assertEqual(self.login().status_code, 200)
        wrong, unknown = self.login(password="nope-nope-1"), self.login(phone="9111111111")
        self.assertEqual((wrong.status_code, unknown.status_code), (401, 401))
        self.assertEqual(wrong.json(), unknown.json())

    def test_lockout_after_five_failures_even_with_right_password(self):
        self.register()
        for _ in range(5):
            self.assertEqual(self.login(password="bad-bad-bad-1").status_code, 401)
        r = self.login()
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (429, "locked"))
        from accounts.models import Customer
        Customer.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.login().status_code, 200)

    def test_bad_session_token_rejected(self):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        self.assertEqual(c.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(APIClient().get("/api/v1/auth/me/").status_code, 401)

    def test_change_password_kills_old_session(self):
        r = self.register()
        c = self.authed(r)
        bad = c.post("/api/v1/auth/password/", {"old_password": "wrong-wrong-1", "new_password": "brand-new-pass-7"}, format="json")
        self.assertEqual(bad.status_code, 400)
        ok = c.post("/api/v1/auth/password/", {"old_password": "correct-horse-9", "new_password": "brand-new-pass-7"}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(c.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(self.authed(ok).get("/api/v1/auth/me/").status_code, 200)
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login(password="brand-new-pass-7").status_code, 200)

    def test_admin_can_reset_password_guests_cannot(self):
        from accounts.models import Customer
        r = self.register()
        cid = Customer.objects.get().id
        U = get_user_model()
        boss = U.objects.create_superuser("boss", password="pw-long-enough-3")
        door = U.objects.create_user("door", password="pw-long-enough-1", is_staff=True)
        from rest_framework.authtoken.models import Token
        def api(u):
            a = APIClient(); a.credentials(HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=u)[0].key}"); return a
        url = f"/api/v1/admin-api/customers/{cid}/reset-password/"
        self.assertIn(self.authed(r).post(url).status_code, (401, 403))
        self.assertEqual(api(door).post(url).status_code, 403)
        listed = api(boss).get("/api/v1/admin-api/customers/?q=9876").json()
        self.assertEqual(len(listed), 1)
        temp = api(boss).post(url).json()["temporary_password"]
        self.assertEqual(self.authed(r).get("/api/v1/auth/me/").status_code, 401)  # old session dead
        lg = self.login(password=temp)
        self.assertEqual(lg.status_code, 200)
        self.assertTrue(lg.json()["customer"]["must_change_password"])
        self.assertEqual(self.login().status_code, 401)

    def test_booking_requires_login(self):
        payload = {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}
        r = APIClient().post("/api/v1/bookings/", payload, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (401, "login_required"))

    def test_temporary_password_must_be_changed_before_booking(self):
        from accounts.models import Customer
        c = self.authed(self.register())
        Customer.objects.update(must_change_password=True)
        r = c.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (403, "password_change_required"))
        c.post("/api/v1/auth/password/", {"old_password": "correct-horse-9", "new_password": "brand-new-pass-7"}, format="json")
        c2 = self.authed(self.login(password="brand-new-pass-7"))
        self.assertEqual(c2.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 1, "accept_terms": True}, format="json").status_code, 201)

    def test_booking_uses_account_identity_not_request_body(self):
        c = self.authed(self.register())
        r = c.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 2, "accept_terms": True,
                                          "phone": "9000000000", "email": "attacker@evil.com", "name": "Mallory"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        b = Booking.objects.get()
        self.assertEqual((b.customer_phone, b.customer_email, b.customer_name, b.customer.phone),
                         ("9876543210", "guest@example.com", "Guest One", "9876543210"))

    def test_my_bookings_shows_only_own_paid_bookings(self):
        a = self.authed(self.register())
        r = a.post("/api/v1/bookings/", {"ticket_type": self.tt.id, "quantity": 2, "accept_terms": True}, format="json")
        self.assertEqual(a.get("/api/v1/me/bookings/").json(), [])  # unpaid not listed
        self.pay(r)
        mine = a.get("/api/v1/me/bookings/").json()
        self.assertEqual((len(mine), mine[0]["serials"], mine[0]["quantity"]), (1, f"{L(1)}-{L(2)}", 2))
        d = self.client.get(f"/api/v1/bookings/{mine[0]['reference']}/?token={mine[0]['access_token']}").json()
        self.assertEqual(d["status"], "paid")
        b = self.authed(self.register(phone="9123456789", email="b@example.com"))
        self.assertEqual(b.get("/api/v1/me/bookings/").json(), [])
        self.assertEqual(APIClient().get("/api/v1/me/bookings/").status_code, 401)


class UPITests(Base):
    def setUp(self):
        super().setUp()
        self.event.upi_id, self.event.upi_payee_name = "grk@upi", "GRK Retreat"
        self.event.save()
        self.admin = get_user_model().objects.create_superuser("boss", "b@x.com", "pw-pw-pw-123")

    def test_booking_returns_upi_details(self):
        d = self.book().json()
        self.assertEqual(d["upi"]["upi_id"], "grk@upi")
        self.assertIn("am=", d["upi"]["link"])
        qr = self.client.get(f"/api/v1/bookings/{d['reference']}/upi-qr.png?token={d['access_token']}")
        self.assertEqual(qr.status_code, 200)
        self.assertEqual(Booking.objects.get().payment_method, "upi")

    def _utr(self, d, utr):
        return self.client.post(f"/api/v1/bookings/{d['reference']}/submit-utr/",
                                {"access_token": d["access_token"], "utr": utr}, format="json")

    def test_utr_validation_and_uniqueness(self):
        d = self.book().json()
        self.assertEqual(self._utr(d, "123").status_code, 400)
        self.assertEqual(self._utr(d, "123456789012").status_code, 200)
        d2 = self.book(phone="9876500000", name="B", email="b@example.com").json()
        r = self._utr(d2, "123456789012")
        self.assertEqual(r.json()["error"]["code"] if "error" in r.json() else r.status_code, "utr_used" if "error" in r.json() else 400)

    def test_utr_is_optional(self):
        d = self.book().json()
        r = self._utr(d, "")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["awaiting_confirmation"])
        self.assertIsNone(Booking.objects.get().upi_utr)

    def test_awaiting_then_admin_confirm_issues_tickets(self):
        d = self.book().json()
        r = self._utr(d, "123456789012").json()
        self.assertTrue(r["awaiting_confirmation"])
        b = Booking.objects.get()
        self.assertEqual(b.status, "pending")
        self.assertTrue(b.expires_at > timezone.now() + timedelta(hours=24))
        self.assertEqual(Ticket.objects.count(), 0)
        services.admin_confirm(b.reference, "boss")
        self.assertEqual(Booking.objects.get().status, "paid")
        self.assertEqual(Ticket.objects.count(), 1)


@override_settings(UPI_ID="env@bank", UPI_PAYEE_NAME="GRK Retreat")
class UPIEnvFallbackTests(Base):
    def test_env_upi_id_used_when_event_has_none(self):
        d = self.book().json()
        self.assertEqual(d["upi"]["upi_id"], "env@bank")
        self.assertIn("pa=env%40bank", d["upi"]["link"])


class DashboardAlertsTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from events.models import Event, TicketType
        from django.utils import timezone
        from datetime import timedelta
        from decimal import Decimal
        self.admin = get_user_model().objects.create_superuser("boss", "b@x.com", "pw-pw-pw-pw-1")
        self.event = Event.objects.create(name="E", slug="e", start_at=timezone.now() + timedelta(days=5), is_published=True)
        self.tt = TicketType.objects.create(event=self.event, name="GA", price=Decimal("699"), total_inventory=3)
        from rest_framework.test import APIClient
        self.c = APIClient()
        self.c.force_authenticate(self.admin)

    def alerts(self):
        return self.c.get("/api/v1/admin-api/dashboard/").json()["alerts"]

    def test_missing_settings_and_low_stock_are_flagged(self):
        texts = " ".join(a["text"] for a in self.alerts())
        self.assertIn("contact phone", texts)
        self.assertIn("only 3 left", texts)

    def test_upi_waiting_is_urgent(self):
        from django.utils import timezone
        from datetime import timedelta
        from decimal import Decimal
        Booking.objects.create(event=self.event, ticket_type=self.tt, quantity=1, customer_name="A", customer_phone="9876543210",
                               customer_email="a@x.com", unit_price=Decimal("699"), subtotal=Decimal("699"), tax=0, fee=0, total=Decimal("699"),
                               status=Booking.Status.PENDING, expires_at=timezone.now() + timedelta(hours=40), upi_utr="123456789012",
                               upi_submitted_at=timezone.now())
        # UTR is optional: a guest who pressed "I have paid" without one must be counted too
        Booking.objects.create(event=self.event, ticket_type=self.tt, quantity=1, customer_name="B", customer_phone="9876543211",
                               customer_email="b@x.com", unit_price=Decimal("699"), subtotal=Decimal("699"), tax=0, fee=0, total=Decimal("699"),
                               status=Booking.Status.PENDING, expires_at=timezone.now() + timedelta(hours=40), upi_submitted_at=timezone.now())
        first = self.alerts()[0]
        self.assertIn("2 UPI payments", first["text"])
        self.assertEqual(first["level"], "red")
        self.assertIn("UPI payment", first["text"])


class DashboardCountsTests(TestCase):
    def test_dashboard_has_registered_and_booked_counts(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient
        from accounts.models import Customer
        u = get_user_model().objects.create_superuser("adm", "a@a.com", "pw-12345-xx")
        c = APIClient(); c.force_authenticate(u)
        r = c.get("/api/v1/admin-api/dashboard/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["registered_guests"], Customer.objects.count())
        self.assertIn("tickets_booked", r.json())


class ClearBookingsTests(Base):
    def test_clear_requires_confirm_and_keeps_guests(self):
        from accounts.models import Customer
        from rest_framework.test import APIClient
        self.pay(self.book(2))
        u = get_user_model().objects.create_superuser("boss2", "b@b.com", "pw-12345-xx")
        c = APIClient(); c.force_authenticate(u)
        self.assertEqual(c.post("/api/v1/admin-api/clear-bookings/", {}, format="json").status_code, 400)
        self.assertEqual(Booking.objects.count(), 1)
        r = c.post("/api/v1/admin-api/clear-bookings/", {"confirm": "DELETE ALL BOOKINGS"}, format="json")
        self.assertEqual((r.status_code, r["X-Deleted"]), (200, "1"))
        self.assertIn(b"GRK-", r.content)  # the CSV backup holds the deleted booking
        self.assertEqual((Booking.objects.count(), Ticket.objects.count()), (0, 0))
        self.assertTrue(Customer.objects.exists())
        self.assertEqual(self.tt.available(), 5)


class PlatformFeeTests(Base):
    def test_platform_fee_is_flat_per_booking_and_in_total(self):
        r = self.book(2)
        b = Booking.objects.get()
        self.assertEqual(b.fee, Decimal("40.00"))
        self.assertEqual(b.total, b.subtotal + b.tax + Decimal("40.00"))
        self.assertIn(f"am={b.total}", r.json()["upi"]["link"])
