from django.conf import settings
from django.views.static import serve
from django.contrib import admin
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from bookings import counter as c
from bookings import views as b
from events.admin_api import EventAdminView, SERIALIZERS, make_viewset
from accounts import views as acc
from events.views import CurrentEventView
from rest_framework.routers import SimpleRouter

router = SimpleRouter()
for _name in SERIALIZERS:
    router.register(rf"admin-api/content/{_name}", make_viewset(_name), basename=f"content-{_name}")

admin.site.site_header = "GRK Retreat Admin"
admin.site.site_title = "GRK Retreat Admin"
admin.site.index_title = "Manage event, images, tickets and bookings"

def healthz(request):
    from django.db import connection
    from django.http import JsonResponse

    try:
        connection.ensure_connection()
    except Exception:  # noqa: BLE001
        return JsonResponse({"status": "db_down"}, status=503)
    return JsonResponse({"status": "ok"})


api = [
    path("event/", CurrentEventView.as_view()),
    path("auth/register/", acc.RegisterView.as_view()),
    path("auth/login/", acc.LoginView.as_view()),
    path("auth/password/", acc.ChangePasswordView.as_view()),
    path("auth/me/", acc.MeView.as_view()),
    path("me/bookings/", acc.MyBookingsView.as_view()),
    path("bookings/", b.CreateBookingView.as_view()),
    path("bookings/find/", b.FindBookingsView.as_view()),
    path("bookings/<str:reference>/", b.BookingDetailView.as_view()),
    path("bookings/<str:reference>/submit-utr/", b.SubmitUTRView.as_view()),
    path("bookings/<str:reference>/upi-qr.png", b.UPIQRView.as_view()),
    path("bookings/<str:reference>/verify-payment/", b.VerifyPaymentView.as_view()),
    path("tickets/<str:ticket_id>/qr.png", b.TicketQRView.as_view()),
    path("payments/razorpay/webhook/", b.razorpay_webhook),
    path("payments/cashfree/webhook/", b.cashfree_webhook),
    path("auth/token/", b.StaffTokenView.as_view()),
    path("checkin/", b.CheckInView.as_view()),
    path("checkin/lookup/", b.CheckInLookupView.as_view()),
    path("bookings/<str:reference>/qr.png", b.BookingQRView.as_view()),
    path("counter/info/", c.CounterInfoView.as_view()),
    path("counter/sell/", c.CounterSellView.as_view()),
    path("counter/sales/", c.CounterSalesView.as_view()),
    path("admin-api/customers/", acc.AdminCustomersView.as_view()),
    path("admin-api/customers/<int:pk>/reset-password/", acc.AdminCustomerResetView.as_view()),
    path("admin-api/team/", c.TeamView.as_view()),
    path("admin-api/team/<int:pk>/", c.TeamUserView.as_view()),
    path("admin-api/event/", EventAdminView.as_view()),
    *router.urls,
    path("admin-api/bookings/", b.AdminBookingsView.as_view()),
    path("admin-api/bookings/<str:reference>/<str:action>/", b.AdminBookingActionView.as_view()),
    path("admin-api/activity/", b.AdminActivityView.as_view()),
    path("admin-api/dashboard/", b.DashboardView.as_view()),
    path("admin-api/bookings.csv", b.BookingsCSVView.as_view()),
]

urlpatterns = [
    path("healthz", healthz),
    path(settings.ADMIN_URL, admin.site.urls),
    path("api/v1/", include(api)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    # Admin-uploaded images. Fine for a single-instance event site; use object storage/CDN to scale.
    re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
]
