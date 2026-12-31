from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from bookings import services
from bookings.models import AuditLog, Booking, Ticket
from bookings.serials import make_label

from .tests import Base


class GateBase(Base):
    def setUp(self):
        super().setUp()
        self.gate = self.api_for(get_user_model().objects.create_user("gate", password="x", is_staff=True))

    def api_for(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def booking(self, qty=1, paid=True, **kw):
        r = self.book(qty, **kw)
        self.assertEqual(r.status_code, 201, r.content)
        if paid:
            self.pay(r)
        return Booking.objects.get(reference=r.json()["reference"])

    def look(self, b=None, code=None):
        code = code or services.booking_qr_payload(b)
        return self.gate.post("/api/v1/checkin/lookup/", {"code": code}, format="json")

    def find(self, q):
        return self.gate.post("/api/v1/checkin/search/", {"q": q}, format="json")


class RefusalReasonTests(GateBase):
    def reason(self, b):
        """The scan and the check-in must both refuse, for the same reason."""
        code = services.booking_qr_payload(b)
        for url in ("/api/v1/checkin/lookup/", "/api/v1/checkin/"):
            r = self.gate.post(url, {"code": code}, format="json")
            self.assertEqual(r.status_code, 400)
        e = r.json()["error"]
        self.assertEqual((e["booking"]["holder"], e["booking"]["reference"]), ("Asha", b.reference))
        log = AuditLog.objects.filter(action="checkin.refused", target=b.reference)
        self.assertEqual([x.detail["reason"] for x in log], [e["code"]] * 2)
        return e["code"]

    def test_each_status_has_its_own_reason(self):
        b = self.booking(paid=False)
        self.assertEqual(self.reason(b), "unpaid")
        now = timezone.now()
        for change, code in [
            ({"upi_submitted_at": now}, "awaiting_confirmation"),
            ({"expires_at": now - timedelta(minutes=1)}, "expired"),
            ({"status": "expired", "upi_submitted_at": None}, "expired"),
            ({"status": "failed"}, "payment_failed"),
            ({"status": "cancelled"}, "cancelled"),
        ]:
            AuditLog.objects.all().delete()
            Booking.objects.filter(pk=b.pk).update(**change)
            self.assertEqual(self.reason(b), code)
        self.assertFalse(Ticket.objects.filter(status="checked_in").exists())

    def test_expired_after_claimed_payment_says_so(self):
        b = self.booking(paid=False)
        Booking.objects.filter(pk=b.pk).update(status="expired", upi_submitted_at=timezone.now())
        self.assertIn("never confirmed", self.look(b).json()["error"]["message"])

    def test_foreign_payment_and_deleted_codes(self):
        self.assertEqual(self.look(code="https://example.com").json()["error"]["code"], "invalid_ticket")
        self.assertEqual(self.look(code="upi://pay?pa=x@y").json()["error"]["code"], "payment_qr")
        b = self.booking()
        code = services.booking_qr_payload(b)
        b.delete()
        self.assertEqual(self.look(code=code).json()["error"]["code"], "not_found")

    def test_duplicate_scan_is_logged_and_names_who_scanned(self):
        b = self.booking()
        code = {"code": services.booking_qr_payload(b)}
        self.assertEqual(self.gate.post("/api/v1/checkin/", code, format="json").status_code, 200)
        self.assertEqual(self.gate.post("/api/v1/checkin/", code, format="json").status_code, 409)
        self.assertTrue(AuditLog.objects.filter(action="checkin.duplicate", target=b.reference).exists())
        d = self.look(b).json()
        self.assertEqual((d["remaining"], d["last_checkin_by"]), (0, "gate"))
        self.assertTrue(d["last_checkin_at"])


class GuestSearchTests(GateBase):
    def test_find_by_serial_range_reference_mobile_and_name(self):
        b = self.booking(2)
        self.booking(name="Ravi", phone="9123456780", email="r@example.com")
        first = make_label(b.tickets.order_by("serial").first().serial)
        for q in (first, first.lower(), services.serial_range(b.tickets.all()), b.reference.lower(),
                  "9876543210", "+91 98765 43210", "98765", "ash"):
            self.assertEqual([x["reference"] for x in self.find(q).json()["results"]], [b.reference], q)

    def test_admit_by_reference_obeys_the_same_limits(self):
        b = self.booking(2)
        body = {"reference": b.reference, "admit": 1}
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").json()["remaining"], 1)
        self.assertEqual(self.gate.post("/api/v1/checkin/", {**body, "admit": 2}, format="json").status_code, 400)
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").json()["remaining"], 0)
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").status_code, 409)
        self.assertTrue(AuditLog.objects.filter(action="checkin.ok").first().detail["without_qr"])

    def test_unpaid_guest_is_found_with_reason_but_cannot_enter(self):
        b = self.booking(paid=False)
        row = self.find("asha").json()["results"][0]
        self.assertEqual((row["reason_code"], row["guests"]), ("unpaid", 0))
        r = self.gate.post("/api/v1/checkin/", {"reference": b.reference}, format="json")
        self.assertEqual(r.json()["error"]["code"], "unpaid")

    def test_paid_booking_listed_before_others(self):
        paid = self.booking()
        self.booking(paid=False)  # newer
        self.assertEqual([x["status"] for x in self.find("asha").json()["results"]], ["paid", "pending"])
        self.assertEqual(self.find("asha").json()["results"][0]["reference"], paid.reference)

    def test_no_match_messages(self):
        self.booking()
        self.assertEqual(self.find("as").status_code, 400)
        self.assertIn("No booking found", self.find("nobody").json()["message"])
        good = make_label(1)
        fake = good[:3] + f"{(int(good[3:5]) + 1) % 100:02d}" + good[5:]
        self.assertIn("not genuine", self.find(fake).json()["message"])

    def test_gate_staff_only(self):
        user = get_user_model().objects.create_user("nobody", password="x")
        for c in (APIClient(), self.api_for(user), self.guest()):
            self.assertIn(c.post("/api/v1/checkin/search/", {"q": "asha"}, format="json").status_code, (401, 403))


class UndoEntryTests(GateBase):
    def setUp(self):
        super().setUp()
        self.boss = self.api_for(get_user_model().objects.create_superuser("boss", password="x"))
        self.b = self.booking(3)
        self.gate.post("/api/v1/checkin/", {"reference": self.b.reference, "admit": 2}, format="json")
        self.url = f"/api/v1/admin-api/bookings/{self.b.reference}/undo-entry/"

    def test_admin_can_undo_and_guests_can_enter_again(self):
        r = self.boss.post(self.url, {"count": 1}, format="json")
        self.assertEqual((r.status_code, r.json()["admitted"], r.json()["remaining"]), (200, 1, 2))
        self.assertEqual(AuditLog.objects.get(action="checkin.undone").detail, {"undone": 1})
        r = self.gate.post("/api/v1/checkin/", {"reference": self.b.reference}, format="json")
        self.assertEqual(r.json()["admitted"], 3)

    def test_bad_counts_change_nothing(self):
        for n in (0, -1, 3, None, "x"):
            self.assertEqual(self.boss.post(self.url, {"count": n}, format="json").status_code, 400)
        self.assertEqual(self.b.tickets.filter(status="checked_in").count(), 2)

    def test_gate_staff_cannot_undo(self):
        self.assertEqual(self.gate.post(self.url, {"count": 1}, format="json").status_code, 403)


class LastEntryTests(GateBase):
    def set_last(self, delta):
        self.event.last_entry_at = timezone.now() + delta if delta else None
        self.event.save()

    def test_cutoff(self):
        b = self.booking(2)
        body = {"reference": b.reference, "admit": 1}
        self.set_last(timedelta(hours=1))
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").status_code, 200)
        self.set_last(timedelta(minutes=-1))
        self.assertEqual(self.look(b).json()["error"]["code"], "entry_closed")
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").json()["error"]["code"], "entry_closed")
        self.set_last(None)
        self.assertEqual(self.gate.post("/api/v1/checkin/", body, format="json").status_code, 200)
        self.set_last(timedelta(minutes=-1))  # everyone is in: say that, not "gate closed"
        self.assertEqual(self.look(b).json()["remaining"], 0)

    def test_editable_in_console(self):
        boss = self.api_for(get_user_model().objects.create_superuser("boss", password="x"))
        for v in ("2026-12-31T22:30:00+05:30", None):
            r = boss.patch("/api/v1/admin-api/event/", {"last_entry_at": v}, format="json")
            self.assertEqual((r.status_code, r.json()["last_entry_at"]), (200, v))
