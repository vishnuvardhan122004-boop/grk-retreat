import csv
import json

from django.conf import settings
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from django.contrib.auth import authenticate

from events.models import Event, TicketType

from . import services
from .auth import token_expired, is_counter, IsSeller
from accounts.auth import CustomerAuthentication
from accounts.models import Customer
from .models import AuditLog, Booking, Ticket
from .serializers import BookingSerializer, CreateBookingSerializer, SubmitUTRSerializer


def client_ip(request):
    """Real client IP behind the platform proxy (same logic DRF throttling uses, honours NUM_PROXIES)."""
    from rest_framework.throttling import BaseThrottle

    return BaseThrottle().get_ident(request)


def err(message, code, http=400):
    return Response({"error": {"code": code, "message": message}}, status=http)


def gate_err(e, http=400):
    """A refusal at the gate: the reason, plus whose booking it is so staff can explain it to the guest."""
    body = {"code": e.code, "message": e.message}
    b = e.booking
    if b is not None:
        body["booking"] = {"reference": b.reference, "holder": b.customer_name, "phone": b.customer_phone,
                           "guests": b.quantity, "ticket_type": b.ticket_type.name, "status": b.status}
    return Response({"error": body}, status=http)


def get_booking_or_404(reference, token):
    """IDOR protection: reference alone is never enough; the unguessable token must match."""
    b = Booking.objects.select_related("event", "ticket_type").filter(reference=reference).first()
    if b is None or not token or not constant_time_compare(b.access_token, token):
        return None
    return b


class CreateBookingView(APIView):
    authentication_classes = [CustomerAuthentication]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "booking"

    @extend_schema(request=CreateBookingSerializer)
    def post(self, request):
        s = CreateBookingSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        cust = getattr(request.user, "customer", None)
        if cust is None:
            return err("Please log in or create an account to book.", "login_required", 401)
        if cust.must_change_password:
            return err("Please set your own password first (My tickets page), then book.", "password_change_required", 403)
        # Identity always comes from the account, never from the request body.
        name, phone, email = cust.name, cust.phone, cust.email
        try:
            booking, _ = services.create_booking(
                ticket_type_id=d["ticket_type"], quantity=d["quantity"], name=name, phone=phone,
                email=email, accept_terms=d["accept_terms"], customer=cust,
                idempotency_key=request.headers.get("Idempotency-Key"), ip=client_ip(request),
            )
        except services.BookingError as e:
            return err(e.message, e.code, 409 if e.code == "sold_out" else 400)
        ev = booking.event
        return Response({
            "reference": booking.reference, "access_token": booking.access_token, "amount": str(booking.total),
            "currency": "INR", "expires_at": booking.expires_at,
            "upi": {"upi_id": services.upi_account(ev)[0], "payee": services.upi_account(ev)[1], "link": services.upi_link(booking),
                    "qr_url": request.build_absolute_uri(
                        f"/api/v1/bookings/{booking.reference}/upi-qr.png?token={booking.access_token}")},
        }, status=201)


class SubmitUTRView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lookup"

    def post(self, request, reference):
        s = SubmitUTRSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        booking = get_booking_or_404(reference, s.validated_data["access_token"])
        if booking is None:
            return err("Booking not found.", "not_found", 404)
        try:
            booking = services.submit_utr(booking, s.validated_data["utr"], ip=client_ip(request))
        except services.BookingError as e:
            return err(e.message, e.code)
        return Response(BookingSerializer(booking, context={"request": request}).data)


class UPIQRView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lookup"

    def get(self, request, reference):
        booking = get_booking_or_404(reference, request.query_params.get("token"))
        if booking is None or booking.status != Booking.Status.PENDING or not services.upi_account(booking.event)[0]:
            return err("Not found.", "not_found", 404)
        import io

        import qrcode

        buf = io.BytesIO()
        qrcode.make(services.upi_link(booking)).save(buf, format="PNG")
        resp = HttpResponse(buf.getvalue(), content_type="image/png")
        resp["Cache-Control"] = "private, no-store"
        return resp


class BookingDetailView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lookup"

    def get(self, request, reference):
        booking = get_booking_or_404(reference, request.query_params.get("token"))
        if booking is None:
            return err("Booking not found.", "not_found", 404)
        return Response(BookingSerializer(booking, context={"request": request}).data)


class FindBookingsView(APIView):
    """Returning guest who typed their details: BOTH the email and mobile number used must match.
    Always answers 200 with a (possibly empty) list so it cannot be used to probe who has booked."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "find"

    def post(self, request):
        email = str(request.data.get("email", "")).strip().lower()
        phone = services.normalize_phone(str(request.data.get("phone", "")))
        out = []
        if "@" in email and len(phone) == 10:
            qs = Booking.objects.filter(customer_email__iexact=email, status=Booking.Status.PAID).select_related(
                "event", "ticket_type").order_by("-paid_at")
            for b in qs:
                if services.normalize_phone(b.customer_phone) != phone:
                    continue
                out.append({"reference": b.reference, "access_token": b.access_token, "event": b.event.name,
                            "ticket_type": b.ticket_type.name, "quantity": b.quantity,
                            "serials": services.serial_range(list(b.tickets.all())), "paid_at": b.paid_at})
        AuditLog.log("booking.find", ip=client_ip(request), found=len(out))
        return Response(out)


class TicketQRView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lookup"

    def get(self, request, ticket_id):
        ticket = Ticket.objects.select_related("booking").filter(ticket_id=ticket_id).first()
        token = request.query_params.get("token")
        if (ticket is None or ticket.booking.status != Booking.Status.PAID or not token
                or not constant_time_compare(ticket.booking.access_token, token)):
            return err("Ticket not found.", "not_found", 404)
        resp = HttpResponse(services.qr_png(ticket), content_type="image/png")
        if request.query_params.get("download"):
            resp["Content-Disposition"] = f'attachment; filename="{ticket.ticket_id}.png"'
        resp["Cache-Control"] = "private, no-store"
        return resp


class StaffTokenView(APIView):
    """Staff login for the check-in app and dashboard. Rate limited."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        user = authenticate(username=request.data.get("username"), password=request.data.get("password"))
        if user is None or not (user.is_staff or is_counter(user)):
            AuditLog.log("auth.failed", actor=str(request.data.get("username", ""))[:60], ip=client_ip(request))
            return err("Invalid credentials.", "invalid_credentials", 401)
        token, created = Token.objects.get_or_create(user=user)
        if not created and token_expired(token):  # stale token: issue a fresh one
            token.delete()
            token = Token.objects.create(user=user)
        AuditLog.log("auth.login", actor=user.username, ip=client_ip(request))
        return Response({"token": token.key, "username": user.username, "is_superuser": user.is_superuser,
                         "can_scan": user.is_staff, "can_sell": True})


class CheckInView(APIView):
    """Staff only. POST {code or reference, admit?}. Without `admit` all remaining guests are admitted."""
    permission_classes = [IsAdminUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkin"

    def post(self, request):
        try:
            admit = request.data.get("admit")
            if admit is not None:
                admit = int(admit)
            result = services.check_in(request.data.get("code", ""), request.user, ip=client_ip(request), admit=admit,
                                       reference=request.data.get("reference"))
        except (TypeError, ValueError):
            return err("Invalid guest count.", "invalid_count")
        except services.BookingError as e:
            return gate_err(e, 409 if e.code == "already_checked_in" else 400)
        return Response(result)


class CheckInLookupView(APIView):
    """Staff scans a QR: show who/how many before admitting (does not change anything)."""
    permission_classes = [IsAdminUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkin"

    def post(self, request):
        try:
            return Response(services.lookup_booking(request.data.get("code", ""), request.user, ip=client_ip(request),
                                                    reference=request.data.get("reference")))
        except services.BookingError as e:
            return gate_err(e)


class CheckInSearchView(APIView):
    """Staff only. POST {q}: find a guest without a QR by serial, booking reference, mobile number or name."""
    permission_classes = [IsAdminUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkin"

    def post(self, request):
        try:
            found = services.search_guests(request.data.get("q", ""))
        except services.BookingError as e:
            return err(e.message, e.code)
        AuditLog.log("checkin.search", actor=request.user.username, ip=client_ip(request), found=len(found["results"]))
        return Response(found)


class BookingQRView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "lookup"

    def get(self, request, reference):
        booking = get_booking_or_404(reference, request.query_params.get("token"))
        if booking is None or booking.status != Booking.Status.PAID:
            return err("Ticket not found.", "not_found", 404)
        resp = HttpResponse(services.booking_qr_png(booking), content_type="image/png")
        if request.query_params.get("download"):
            resp["Content-Disposition"] = f'attachment; filename="{booking.reference}.png"'
        resp["Cache-Control"] = "private, no-store"
        return resp


class IsSuperUser(IsAdminUser):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_active and request.user.is_superuser)


def build_alerts():
    """Things the organiser should look at, most urgent first. Each: level (red/amber/info), text, tab to open."""
    from datetime import timedelta

    from django.utils import timezone

    now = timezone.now()
    out = []

    def add(level, text, tab=None, filter=None):
        out.append({"level": level, "text": text, "tab": tab, "filter": filter})

    # UPI payments waiting for the organiser to check the bank and confirm
    # (UTR is optional, so "the guest said they paid" is upi_submitted_at, not upi_utr)
    waiting = Booking.objects.filter(status=Booking.Status.PENDING, upi_submitted_at__isnull=False)
    n = waiting.count()
    if n:
        oldest = waiting.order_by("upi_submitted_at").first().upi_submitted_at
        age = int((now - oldest).total_seconds() // 3600) if oldest else 0
        add("red", f"{n} UPI payment{'s' if n != 1 else ''} waiting for you to confirm"
                   f"{f' (oldest {age}h ago)' if age >= 1 else ''}. Check your bank, then press Confirm.", "Bookings", "pending")
    lapsing = waiting.filter(expires_at__lte=now + timedelta(hours=6), expires_at__gt=now).count()
    if lapsing:
        add("red", f"{lapsing} UPI booking{'s' if lapsing != 1 else ''} will expire within 6 hours. Confirm or the seats are released.", "Bookings", "pending")
    # A guest who paid by UPI after the hold expired still has a UTR on an expired booking
    late = Booking.objects.filter(status=Booking.Status.EXPIRED, upi_submitted_at__isnull=False).count()
    if late:
        add("amber", f"{late} expired booking{'s' if late != 1 else ''} say the guest paid by UPI. If the money arrived, confirm them.", "Bookings", "expired")

    # Stock
    for t in TicketType.objects.filter(is_active=True):
        left = t.available()
        low = max(5, round(t.total_inventory * 0.1))
        if t.total_inventory and left == 0:
            add("red", f"{t.name}: sold out online.", "Edit site")
        elif t.total_inventory and left <= low:
            add("amber", f"{t.name}: only {left} left online.", "Edit site")
        if t.offline_inventory:
            ol = t.offline_available()
            if ol == 0:
                add("amber", f"{t.name}: counter stock is finished.", "Edit site")
            elif ol <= 5:
                add("amber", f"{t.name}: only {ol} counter ticket{'s' if ol != 1 else ''} left.", "Edit site")

    # Settings
    ev = Event.objects.filter(is_published=True).first() or Event.objects.first()
    if ev is None:
        add("red", "No event exists yet.", "Edit site")
        return out
    if not ev.is_published:
        add("red", "The event is not published, so guests cannot see or book it.", "Edit site")
    if not TicketType.objects.filter(event=ev, is_active=True).exists():
        add("red", "No active ticket type. Guests cannot book.", "Edit site")
    if not services.upi_account(ev)[0]:
        add("red", "No UPI ID is set, so guests cannot pay. Set UPI_ID or the event UPI field.", "Edit site")
    for field, label in [("contact_phone", "contact phone"), ("contact_email", "contact email"), ("venue_address", "venue address"),
                         ("map_embed_url", "map"), ("instagram_url", "Instagram link")]:
        v = getattr(ev, field) or ""
        if not v.strip() or "PLACEHOLDER" in v.upper():
            add("amber", f"The {label} is empty, so it is missing from the website.", "Edit site")
    if ev.tax_percent and ev.tax_percent > 0:
        add("info", f"An extra charge of {ev.tax_percent}% is added at checkout. Set it to 0 if the price should be final.", "Edit site")
    if not ev.faqs.exclude(answer="").exclude(answer__icontains="PLACEHOLDER").exists():
        add("info", "FAQ answers are not filled in.", "Edit site")
    if not settings.DEBUG and not services_has_staff():
        add("amber", "No gate scanner or counter account exists yet.", "Team")
    return out


def services_has_staff():
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(is_active=True, is_superuser=False).exists()


class DashboardView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        services.expire_stale_bookings()  # lapsed holds would otherwise still count as "pending"
        paid = Booking.objects.filter(status=Booking.Status.PAID)
        by_status = {s: 0 for s in Booking.Status.values}
        by_status.update({r["status"]: r["n"] for r in Booking.objects.order_by().values("status").annotate(n=Count("id"))})
        by_cat = paid.values("ticket_type__name").annotate(tickets=Sum("quantity"), revenue=Sum("total"))
        inventory = [
            {"ticket_type": t.name, "total": t.total_inventory, "available": t.available(),
             "offline_total": t.offline_inventory, "offline_available": t.offline_available()}
            for t in TicketType.objects.all()
        ]
        # Only tickets that still admit someone (cancelled bookings leave VOID tickets behind)
        tickets = Ticket.objects.filter(booking__status=Booking.Status.PAID).exclude(status=Ticket.Status.VOID).aggregate(
            issued=Count("id"), checked_in=Count("id", filter=Q(status=Ticket.Status.CHECKED_IN))
        )
        return Response({
            # Real bookings: paid, plus unpaid ones still holding seats. Expired/failed/cancelled are listed apart.
            "total_bookings": by_status["paid"] + by_status["pending"],
            "bookings_by_status": by_status,
            "paid_bookings": paid.count(),
            "revenue": paid.aggregate(s=Sum("total"))["s"] or 0,
            "sales_by_category": list(by_cat),
            "inventory": inventory,
            "checkins": tickets,
            "pending_confirmations": Booking.objects.filter(
                status=Booking.Status.PENDING, upi_submitted_at__isnull=False).count(),
            "registered_guests": Customer.objects.count(),
            "tickets_booked": paid.aggregate(n=Sum("quantity"))["n"] or 0,
            "by_channel": list(paid.values("channel", "payment_method").annotate(
                tickets=Sum("quantity"), revenue=Sum("total"))),
            "alerts": build_alerts(),
        })


def _csv_safe(v):
    v = str(v)
    return "'" + v if v[:1] in "=+-@" else v  # neutralise spreadsheet formula injection


def _bookings_csv_response():
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="bookings.csv"'
    w = csv.writer(resp)
    w.writerow(["reference", "status", "channel", "payment", "name", "phone", "email", "ticket_type", "quantity", "total", "created_at"])
    for b in Booking.objects.select_related("ticket_type").iterator():
        w.writerow([b.reference, b.status, b.channel, b.payment_method, _csv_safe(b.customer_name), _csv_safe(b.customer_phone),
                    _csv_safe(b.customer_email), b.ticket_type.name, b.quantity, b.total, b.created_at.isoformat()])
    return resp


class BookingsCSVView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        AuditLog.log("export.bookings_csv", actor=request.user.username, ip=client_ip(request))
        return _bookings_csv_response()


class ClearBookingsView(APIView):
    """Superuser: delete EVERY booking (and its tickets) so the event starts from zero. Guest accounts, events and
    ticket types stay. The response is a CSV of what was deleted, so there is always a copy."""
    permission_classes = [IsSuperUser]

    def post(self, request):
        if request.data.get("confirm") != "DELETE ALL BOOKINGS":
            return err('Type DELETE ALL BOOKINGS to confirm.', "confirm_required", 400)
        resp = _bookings_csv_response()
        n = Booking.objects.count()
        Booking.objects.all().delete()  # tickets and payment rows cascade
        AuditLog.log("bookings.cleared", actor=request.user.username, ip=client_ip(request), deleted=n)
        resp["X-Deleted"] = str(n)
        return resp


class AdminBookingsView(APIView):
    """Superuser: searchable booking list (?q=, ?status=, ?page=)."""
    permission_classes = [IsSuperUser]

    def get(self, request):
        services.expire_stale_bookings()
        qs = Booking.objects.select_related("ticket_type").prefetch_related("tickets")
        status_ = request.query_params.get("status")
        if status_:
            qs = qs.filter(status=status_)
        q = request.query_params.get("q", "").strip()
        if q:
            cond = (Q(reference__icontains=q) | Q(customer_name__icontains=q)
                    | Q(customer_phone__icontains=q) | Q(customer_email__icontains=q))
            from .serials import parse_label
            n = parse_label(q)  # search by serial like A004712 (only genuine codes match)
            if n:
                cond |= Q(tickets__serial=n)
            qs = qs.filter(cond).distinct()
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
        except ValueError:
            page = 1
        size = 50
        total = qs.count()
        rows = []
        for b in qs[(page - 1) * size: page * size]:
            guests = [t for t in b.tickets.all() if t.status != Ticket.Status.VOID]
            rows.append({
                "reference": b.reference, "status": b.status, "channel": b.channel, "payment_method": b.payment_method,
                "name": b.customer_name, "phone": b.customer_phone,
                "email": b.customer_email, "ticket_type": b.ticket_type.name, "quantity": b.quantity,
                "total": str(b.total), "created_at": b.created_at, "paid_at": b.paid_at, "utr": b.upi_utr, "claimed_paid": b.upi_submitted_at is not None,
                "serials": services.serial_range(guests), "guests": len(guests), "admitted": sum(1 for t in guests if t.status == Ticket.Status.CHECKED_IN),
            })
        return Response({"count": total, "page": page, "page_size": size, "results": rows})


class AdminBookingActionView(APIView):
    """Superuser: POST admin-api/bookings/<reference>/<confirm|cancel|undo-entry>/."""
    permission_classes = [IsSuperUser]

    def post(self, request, reference, action):
        try:
            if action == "confirm":
                b = services.admin_confirm(reference, request.user.username, ip=client_ip(request))
            elif action == "cancel":
                b = services.admin_cancel(reference, request.user.username,
                                          reason=str(request.data.get("reason", "")), ip=client_ip(request))
            elif action == "undo-entry":
                try:
                    count = int(request.data.get("count"))
                except (TypeError, ValueError):
                    return err("Invalid guest count.", "invalid_count")
                return Response(services.undo_check_in(reference, request.user.username, count, ip=client_ip(request)))
            else:
                return err("Unknown action.", "bad_action", 404)
        except services.BookingError as e:
            return err(e.message, e.code, 404 if e.code == "not_found" else 400)
        return Response({"reference": b.reference, "status": b.status})


class AdminActivityView(APIView):
    """Superuser: latest audit trail (bookings, payments, webhooks, logins, check-ins)."""
    permission_classes = [IsSuperUser]

    def get(self, request):
        qs = AuditLog.objects.all()
        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action__startswith=action)
        return Response([
            {"at": a.created_at, "action": a.action, "actor": a.actor, "target": a.target,
             "ip": a.ip_address, "detail": a.detail}
            for a in qs[:200]
        ])
