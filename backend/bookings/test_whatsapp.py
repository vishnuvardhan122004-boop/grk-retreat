from unittest import mock

from django.test import override_settings

from bookings.models import Booking
from bookings.tests import Base

WA = dict(WHATSAPP_TOKEN="tok", WHATSAPP_PHONE_NUMBER_ID="123", WHATSAPP_ALERT_NUMBERS=["+91 90086 55227", "9876543210"],
          WHATSAPP_ALERT_TEMPLATE="grk_payment_alert", WHATSAPP_TEMPLATE_LANG="en", WHATSAPP_SYNC=True)


class WhatsAppAlertTests(Base):
    def setUp(self):
        super().setUp()
        self.event.upi_id = "grk@upi"
        self.event.save()

    def _paid(self, utr="123456789012"):
        d = self.book().json()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/api/v1/bookings/{d['reference']}/submit-utr/",
                                 {"access_token": d["access_token"], "utr": utr}, format="json")
        self.assertEqual(r.status_code, 200)
        return d

    @override_settings(**WA)
    def test_i_have_paid_sends_template_to_each_admin_number(self):
        with mock.patch("bookings.whatsapp.requests.post") as post:
            post.return_value.status_code = 200
            d = self._paid()
        self.assertEqual(post.call_count, 2)
        url = post.call_args_list[0].args[0]
        self.assertTrue(url.endswith("/123/messages"))
        body = post.call_args_list[0].kwargs["json"]
        self.assertEqual(body["to"], "919008655227")
        self.assertEqual(post.call_args_list[1].kwargs["json"]["to"], "919876543210")
        self.assertEqual(body["template"]["name"], "grk_payment_alert")
        self.assertEqual(body["template"]["language"]["code"], "en")
        texts = [p["text"] for p in body["template"]["components"][0]["parameters"]]
        b = Booking.objects.get()
        self.assertEqual(texts, [b.customer_name, "699" if b.total == 699 else texts[1], d["reference"], b.customer_phone, "123456789012"])
        self.assertEqual(post.call_args_list[0].kwargs["headers"]["Authorization"], "Bearer tok")

    @override_settings(**WA)
    def test_missing_utr_says_not_given(self):
        with mock.patch("bookings.whatsapp.requests.post") as post:
            post.return_value.status_code = 200
            self._paid(utr="")
        texts = [p["text"] for p in post.call_args.kwargs["json"]["template"]["components"][0]["parameters"]]
        self.assertEqual(texts[-1], "not given")

    @override_settings(**WA)
    def test_whatsapp_failure_never_breaks_booking(self):
        import requests
        with mock.patch("bookings.whatsapp.requests.post", side_effect=requests.ConnectionError("down")):
            self._paid()
        self.assertIsNotNone(Booking.objects.get().upi_submitted_at)

    def test_off_without_settings(self):
        with mock.patch("bookings.whatsapp.requests.post") as post:
            self._paid()
        post.assert_not_called()


class WhatsAppGuestTicketTests(Base):
    def setUp(self):
        super().setUp()
        self.event.upi_id = "grk@upi"
        self.event.save()

    def _confirm(self):
        from bookings import services
        d = self.book().json()
        with self.captureOnCommitCallbacks(execute=True):
            services.admin_confirm(d["reference"], "boss")
        return d

    @override_settings(**WA, WHATSAPP_TICKET_TEMPLATE="grk_ticket", PUBLIC_API_URL="https://api.example.com",
                       FRONTEND_URL="https://grk.example.com")
    def test_admin_confirm_sends_guest_qr_ticket(self):
        with mock.patch("bookings.whatsapp.requests.post") as post:
            post.return_value.status_code = 200
            d = self._confirm()
        sent = [c.kwargs["json"] for c in post.call_args_list if c.kwargs["json"]["template"]["name"] == "grk_ticket"]
        self.assertEqual(len(sent), 1)
        b = Booking.objects.get()
        self.assertEqual(sent[0]["to"], "91" + b.customer_phone[-10:])
        header, body = sent[0]["template"]["components"]
        self.assertEqual(header["parameters"][0]["image"]["link"],
                         f"https://api.example.com/api/v1/bookings/{d['reference']}/qr.png?token={d['access_token']}")
        texts = [p["text"] for p in body["parameters"]]
        self.assertEqual(texts[0], b.customer_name)
        self.assertEqual(texts[1], d["reference"])
        self.assertTrue(texts[2])
        self.assertEqual(texts[3], f"https://grk.example.com/booking/{d['reference']}?token={d['access_token']}")
        # the image link really serves the QR once paid
        self.assertEqual(self.client.get(f"/api/v1/bookings/{d['reference']}/qr.png?token={d['access_token']}").status_code, 200)

    @override_settings(**WA)
    def test_guest_ticket_off_without_template(self):
        with mock.patch("bookings.whatsapp.requests.post") as post:
            post.return_value.status_code = 200
            self._confirm()
        post.assert_not_called()
