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
    return {"name": c.name, "phone": c.phone, "email": c.email, "must_change_password": c.must_change_password}


def session_payload(c):
    return {"session": services.issue_session(c), "customer": profile(c)}


class RegisterView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        d = request.data
        try:
            c = services.register(name=str(d.get("name", "")), phone=str(d.get("phone", "")),
                                  email=str(d.get("email", "")), password=str(d.get("password", "")), ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response(session_payload(c), status=201)


class LoginView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        try:
            c = services.login(str(request.data.get("phone", "")), str(request.data.get("password", "")), ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response(session_payload(c))


class CustomerView(APIView):
    authentication_classes = [CustomerAuthentication]

    def _cust(self, request):
        return getattr(request.user, "customer", None)


def _unauth():
    return Response({"error": {"code": "unauthenticated", "message": "Please log in."}}, status=401)


class MeView(CustomerView):
    def get(self, request):
        c = self._cust(request)
        return Response(profile(c)) if c else _unauth()


class ChangePasswordView(CustomerView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        c = self._cust(request)
        if c is None:
            return _unauth()
        try:
            services.change_password(c, str(request.data.get("old_password", "")),
                                     str(request.data.get("new_password", "")), ip=ip_of(request))
        except services.AccountError as e:
            return err(e)
        return Response(session_payload(c))  # fresh session; the old one is now invalid


class MyBookingsView(CustomerView):
    """The logged-in guest's paid bookings. Returns the per-booking access token so the normal ticket page works."""

    def get(self, request):
        c = self._cust(request)
        if c is None:
            return _unauth()
        from bookings.services import serial_range

        out = []
        awaiting = Booking.objects.filter(customer=c, status=Booking.Status.PENDING, upi_submitted_at__isnull=False) \
            .select_related("event", "ticket_type").order_by("-created_at")
        for b in awaiting:  # UPI payments the organiser has not confirmed yet
            out.append({"reference": b.reference, "access_token": b.access_token, "event": b.event.name,
                        "ticket_type": b.ticket_type.name, "quantity": b.quantity, "serials": "",
                        "awaiting": True, "paid_at": None})
        for b in Booking.objects.filter(customer=c, status=Booking.Status.PAID).select_related("event", "ticket_type") \
                .order_by("-paid_at"):
            out.append({"reference": b.reference, "access_token": b.access_token, "event": b.event.name,
                        "ticket_type": b.ticket_type.name, "quantity": b.quantity,
                        "serials": serial_range(list(b.tickets.all())), "paid_at": b.paid_at})
        return Response(out)


# ---- Admin console (superusers only): find a guest and issue a temporary password ----
from bookings.views import IsSuperUser, client_ip  # noqa: E402


class AdminCustomersView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        from django.db.models import Q

        from .models import Customer

        q = str(request.query_params.get("q", "")).strip()
        qs = Customer.objects.order_by("-created_at")
        if q:
            qs = qs.filter(Q(phone__icontains=q) | Q(name__icontains=q) | Q(email__icontains=q))
        return Response([{"id": c.id, "name": c.name, "phone": c.phone, "email": c.email, "created_at": c.created_at,
                          "last_login_at": c.last_login_at, "locked": bool(c.locked_until and c.locked_until > __import__("django").utils.timezone.now())}
                         for c in qs[:50]])


class AdminCustomerResetView(APIView):
    permission_classes = [IsSuperUser]

    def post(self, request, pk):
        from .models import Customer

        c = Customer.objects.filter(pk=pk).first()
        if c is None:
            return Response({"error": {"code": "not_found", "message": "Guest not found."}}, status=404)
        temp = services.admin_reset_password(c, actor=request.user.username, ip=client_ip(request))
        return Response({"temporary_password": temp, "phone": c.phone})
