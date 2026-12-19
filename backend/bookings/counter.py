"""Offline (counter) sales and the admin's team management. Counter staff never see admin data."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from events.models import TicketType

from . import services
from .auth import COUNTER_GROUP, IsSeller
from .models import AuditLog, Booking, Ticket
from .views import IsSuperUser, client_ip, err

User = get_user_model()
MAX_ADMINS = 3


def sale_row(b):
    guests = [t for t in b.tickets.all() if t.status != Ticket.Status.VOID]
    return {"reference": b.reference, "name": b.customer_name, "phone": b.customer_phone, "quantity": b.quantity,
            "total": str(b.total), "payment_method": b.payment_method, "status": b.status, "at": b.paid_at,
            "serials": services.serial_range(guests), "sold_by": b.sold_by.username if b.sold_by else ""}


class CounterInfoView(APIView):
    """Ticket types with the counter stock left, plus today's totals for this seller."""
    permission_classes = [IsSeller]

    def get(self, request):
        types = [{"id": t.id, "name": t.name, "price": str(t.price), "available": t.offline_available(),
                  "total": t.offline_inventory}
                 for t in TicketType.objects.filter(is_active=True, event__is_published=True)]
        mine = Booking.objects.filter(channel=Booking.Channel.OFFLINE, status=Booking.Status.PAID,
                                      sold_by=request.user, paid_at__date=timezone.localdate())
        totals = {r["payment_method"]: {"tickets": r["tickets"], "amount": str(r["amount"])}
                  for r in mine.values("payment_method").annotate(tickets=Sum("quantity"), amount=Sum("total"))}
        return Response({"ticket_types": types, "today": totals, "username": request.user.username})


class CounterSellView(APIView):
    permission_classes = [IsSeller]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkin"

    def post(self, request):
        d = request.data
        name = re.sub(r"\s+", " ", str(d.get("name", ""))).strip()
        if len(name) < 2:
            return err("Enter the buyer's name.", "invalid_name")
        phone = re.sub(r"\D", "", str(d.get("phone", "")))[-10:]
        if phone and len(phone) != 10:
            return err("Mobile number must be 10 digits (or leave it empty).", "invalid_phone")
        try:
            booking = services.counter_sale(
                seller=request.user, ticket_type_id=int(d.get("ticket_type") or 0), quantity=int(d.get("quantity") or 0),
                name=name, phone=phone, method=d.get("payment_method"), ip=client_ip(request))
        except (TypeError, ValueError):
            return err("Invalid quantity.", "invalid_quantity")
        except services.BookingError as e:
            return err(e.message, e.code, 409 if e.code == "sold_out" else 400)
        from .serializers import BookingSerializer
        data = BookingSerializer(booking, context={"request": request}).data
        return Response({**data, "access_token": booking.access_token, "phone": phone}, status=201)


class CounterSalesView(APIView):
    """Recent counter sales: own sales for counter staff, everyone's for admins."""
    permission_classes = [IsSeller]

    def get(self, request):
        qs = Booking.objects.filter(channel=Booking.Channel.OFFLINE).select_related("sold_by").prefetch_related("tickets")
        if not request.user.is_superuser:
            qs = qs.filter(sold_by=request.user)
        return Response([sale_row(b) for b in qs[:50]])


# ---- Team management (superuser) ----

def team_row(u):
    if u.is_superuser:
        role = "admin"
    elif u.groups.filter(name=COUNTER_GROUP).exists():
        role = "counter"
    else:
        role = "staff"
    return {"id": u.id, "username": u.username, "role": role, "is_active": u.is_active}


class TeamView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        users = [team_row(u) for u in User.objects.order_by("-is_superuser", "username")
                 if u.is_staff or u.is_superuser or u.groups.filter(name=COUNTER_GROUP).exists()]
        admins = sum(1 for u in users if u["role"] == "admin" and u["is_active"])
        return Response({"users": users, "max_admins": MAX_ADMINS, "admins": admins})

    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        role = request.data.get("role")
        if not re.fullmatch(r"[\w.@+-]{3,40}", username):
            return err("Username must be 3-40 letters, digits or . _ - @ +", "invalid_username")
        if role not in ("admin", "staff", "counter"):
            return err("Role must be admin, staff or counter.", "invalid_role")
        if User.objects.filter(username__iexact=username).exists():
            return err("That username is taken.", "username_taken")
        if role == "admin" and User.objects.filter(is_superuser=True).count() >= MAX_ADMINS:
            return err(f"At most {MAX_ADMINS} admin accounts are allowed.", "admin_limit")
        try:
            validate_password(password)
        except ValidationError as e:
            return err(" ".join(e.messages), "weak_password")
        u = User(username=username, is_staff=role in ("admin", "staff"), is_superuser=role == "admin")
        u.set_password(password)
        try:
            u.save()
        except ValidationError as e:
            return err(" ".join(e.messages), "admin_limit")
        if role == "counter":
            u.groups.add(Group.objects.get_or_create(name=COUNTER_GROUP)[0])
        AuditLog.log("admin.team.create", actor=request.user.username, target=username, role=role)
        return Response(team_row(u), status=201)


class TeamUserView(APIView):
    """PATCH {password?, is_active?}. Changing a password signs that user out everywhere."""
    permission_classes = [IsSuperUser]

    def patch(self, request, pk):
        u = User.objects.filter(pk=pk).first()
        if u is None:
            return err("User not found.", "not_found", 404)
        if "is_active" in request.data:
            active = bool(request.data["is_active"])
            if not active and u.pk == request.user.pk:
                return err("You cannot deactivate your own account.", "self_deactivate")
            if active and u.is_superuser and not u.is_active and User.objects.filter(
                    is_superuser=True, is_active=True).count() >= MAX_ADMINS:
                return err(f"At most {MAX_ADMINS} admin accounts are allowed.", "admin_limit")
            u.is_active = active
            AuditLog.log("admin.team.active", actor=request.user.username, target=u.username, active=active)
        pw = request.data.get("password")
        if pw:
            try:
                validate_password(str(pw), u)
            except ValidationError as e:
                return err(" ".join(e.messages), "weak_password")
            u.set_password(str(pw))
            Token.objects.filter(user=u).delete()
            AuditLog.log("admin.team.password", actor=request.user.username, target=u.username)
        u.save()
        return Response(team_row(u))
