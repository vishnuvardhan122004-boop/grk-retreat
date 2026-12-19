from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient

from .models import Booking
from .tests import Base

User = get_user_model()


def login(u, p):
    c = APIClient()
    r = c.post("/api/v1/auth/token/", {"username": u, "password": p}, format="json")
    assert r.status_code == 200, r.content
    c.credentials(HTTP_AUTHORIZATION=f"Token {r.json()['token']}")
    return c


class CounterTests(Base):
    def setUp(self):
        super().setUp()
        self.tt.offline_inventory = 3
        self.tt.save()
        User.objects.create_superuser("boss", password="pw-long-enough-3")
        u = User.objects.create_user("door", password="pw-long-enough-1")
        u.groups.add(Group.objects.create(name="counter"))
        self.door, self.boss = login("door", "pw-long-enough-1"), login("boss", "pw-long-enough-3")

    def sell(self, qty=1, method="cash", c=None, **kw):
        return (c or self.door).post("/api/v1/counter/sell/", {
            "ticket_type": self.tt.id, "quantity": qty, "name": "Ravi", "phone": "", "payment_method": method, **kw},
            format="json")

    def test_sell_cash_and_upi_issue_tickets(self):
        r = self.sell(2, "cash")
        self.assertEqual(r.status_code, 201, r.content)
        d = r.json()
        self.assertEqual((d["status"], d["payment_method"], d["channel"]), ("paid", "cash", "offline"))
        self.assertEqual(len(d["tickets"]), 2)
        self.assertTrue(d["qr_url"])
        self.assertEqual(Decimal(d["fee"]), 0)
        self.assertEqual(self.sell(1, "upi").json()["payment_method"], "upi")

    def test_offline_and_online_stock_are_separate(self):
        self.assertEqual(self.sell(3).status_code, 201)
        self.assertEqual(self.sell(1).status_code, 409)
        self.assertEqual(self.book(4).status_code, 201)  # online stock untouched
        self.assertEqual(self.tt.available(), 1)
        self.assertEqual(self.tt.offline_available(), 0)

    def test_bad_method_and_anonymous(self):
        self.assertEqual(self.sell(1, "card").status_code, 400)
        self.assertIn(self.client.post("/api/v1/counter/sell/", {}, format="json").status_code, (401, 403))

    def test_counter_user_cannot_scan_or_use_admin(self):
        self.assertEqual(self.door.get("/api/v1/admin-api/team/").status_code, 403)
        self.assertEqual(self.door.post("/api/v1/checkin/lookup/", {"code": "x"}, format="json").status_code, 403)
        self.assertEqual(self.door.get("/api/v1/admin-api/bookings/").status_code, 403)

    def test_counter_ticket_scans_at_gate(self):
        d = self.sell(2, "upi").json()
        from . import services
        code = services.booking_qr_payload(Booking.objects.get(reference=d["reference"]))
        r = self.boss.post("/api/v1/checkin/", {"code": code}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["just_admitted"], 2)

    def test_admin_sees_channel_and_dashboard(self):
        self.sell(1, "cash")
        rows = self.boss.get("/api/v1/admin-api/bookings/").json()["results"]
        self.assertEqual((rows[0]["channel"], rows[0]["payment_method"]), ("offline", "cash"))
        self.assertEqual(self.boss.get("/api/v1/admin-api/dashboard/").json()["inventory"][0]["offline_available"], 2)

    def test_admin_sets_offline_limit(self):
        r = self.boss.patch(f"/api/v1/admin-api/content/tickets/{self.tt.id}/", {"offline_inventory": 50}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["offline_inventory"], 50)


class TeamTests(Base):
    def setUp(self):
        super().setUp()
        User.objects.create_superuser("boss", password="pw-long-enough-3")
        self.boss = login("boss", "pw-long-enough-3")

    def make(self, name, role, pw="pw-long-enough-9"):
        return self.boss.post("/api/v1/admin-api/team/", {"username": name, "password": pw, "role": role}, format="json")

    def test_max_three_admins(self):
        self.assertEqual(self.make("admin2", "admin").status_code, 201)
        self.assertEqual(self.make("admin3", "admin").status_code, 201)
        r = self.make("admin4", "admin")
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "admin_limit"))
        with self.assertRaises(ValidationError):
            User.objects.create_superuser("admin5", password="pw-long-enough-9")
        self.assertEqual(self.make("gate1", "staff").status_code, 201)  # staff not capped

    def test_reset_password_logs_user_out(self):
        self.make("door", "counter")
        door = login("door", "pw-long-enough-9")
        r = self.boss.patch(f"/api/v1/admin-api/team/{User.objects.get(username='door').id}/",
                            {"password": "brand-new-pass-77"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(door.get("/api/v1/counter/info/").status_code, 401)
        login("door", "brand-new-pass-77")

    def test_weak_password_rejected_and_deactivate(self):
        self.assertEqual(self.make("x1", "staff", pw="123").status_code, 400)
        self.make("door", "counter")
        uid = User.objects.get(username="door").id
        self.boss.patch(f"/api/v1/admin-api/team/{uid}/", {"is_active": False}, format="json")
        r = APIClient().post("/api/v1/auth/token/", {"username": "door", "password": "pw-long-enough-9"}, format="json")
        self.assertEqual(r.status_code, 401)
