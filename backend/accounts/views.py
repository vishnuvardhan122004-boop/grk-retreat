from django.conf import settings
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from bookings.models import Booking

from . import services
from .auth import CustomerAuthentication


def ip_of(request):
    from rest_framework.throttling import BaseThrottle

    return BaseThrottle().get_ident(request)


def err(e):
    return Response({"error": {"code": e.code, "message": e.message}}, status=e.http)


def profile(c):
    return {"email": c.email, "name": c.name, "picture": c.picture, "phone": c.phone, "phone_verified": c.phone_verified}


def login_required() -> bool:
    return bool(settings.REQUIRE_CUSTOMER_LOGIN)


class ConfigView(APIView):
    def get(self, request):
        return Response({"login_required": login_required(), "google_client_id": settings.GOOGLE_CLIENT_ID,
                         "google_enabled": bool(settings.GOOGLE_CLIENT_ID),
                         "phone_verification": bool(settings.REQUIRE_PHONE_VERIFICATION)})


class GoogleLoginView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        try:
            cust = services.login_with_google(str(request.data.get("credential", "")), ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response({"session": services.issue_session(cust), "customer": profile(cust)})


class CustomerView(APIView):
    authentication_classes = [CustomerAuthentication]

    def _cust(self, request):
        return getattr(request.user, "customer", None)


class MeView(CustomerView):
    def get(self, request):
        c = self._cust(request)
        if c is None:
            return Response({"error": {"code": "unauthenticated", "message": "Sign in required."}}, status=401)
        return Response(profile(c))

    def patch(self, request):
        c = self._cust(request)
        if c is None:
            return Response({"error": {"code": "unauthenticated", "message": "Sign in required."}}, status=401)
        name = str(request.data.get("name", "")).strip()[:120]
        if len(name) >= 2:
            c.name = name
            c.save(update_fields=["name"])
        if "phone" in request.data:
            if settings.REQUIRE_PHONE_VERIFICATION:  # with SMS on, the phone can only be set by verifying a code
                return Response({"error": {"code": "verify_required", "message": "Verify your number by SMS."}}, status=403)
            try:
                c.phone, c.phone_verified_at = services.normalize_phone(str(request.data["phone"])), None
            except services.AccountError as e:
                return err(e)
            c.save(update_fields=["phone", "phone_verified_at"])
        return Response(profile(c))


class SendCodeView(CustomerView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp"

    def post(self, request):
        c = self._cust(request)
        if c is None:
            return Response({"error": {"code": "unauthenticated", "message": "Sign in required."}}, status=401)
        try:
            services.send_code(c, str(request.data.get("phone", "")), ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response({"sent": True})


class VerifyCodeView(CustomerView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp"

    def post(self, request):
        c = self._cust(request)
        if c is None:
            return Response({"error": {"code": "unauthenticated", "message": "Sign in required."}}, status=401)
        try:
            c = services.verify_code(c, str(request.data.get("phone", "")), str(request.data.get("code", "")),
                                     ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response(profile(c))


class MyBookingsView(CustomerView):
    """The signed-in guest's paid bookings. Returns the per-booking access token so the normal ticket page works."""

    def get(self, request):
        c = self._cust(request)
        if c is None:
            return Response({"error": {"code": "unauthenticated", "message": "Sign in required."}}, status=401)
        from bookings.services import serial_range

        out = []
        for b in Booking.objects.filter(customer=c, status=Booking.Status.PAID).select_related("event", "ticket_type") \
                .order_by("-paid_at"):
            out.append({"reference": b.reference, "access_token": b.access_token, "event": b.event.name,
                        "ticket_type": b.ticket_type.name, "quantity": b.quantity,
                        "serials": serial_range(list(b.tickets.all())), "paid_at": b.paid_at})
        return Response(out)
