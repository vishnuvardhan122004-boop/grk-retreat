from django.contrib import admin

from .models import AuditLog, Booking, Payment, Ticket, WebhookEvent


class ReadOnlyMixin:
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class TicketInline(ReadOnlyMixin, admin.TabularInline):
    model = Ticket
    extra = 0
    readonly_fields = ("ticket_id", "status", "checked_in_at", "checked_in_by")


class PaymentInline(ReadOnlyMixin, admin.TabularInline):
    model = Payment
    extra = 0
    readonly_fields = [f.name for f in Payment._meta.fields]


@admin.register(Booking)
class BookingAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("reference", "customer_name", "customer_phone", "ticket_type", "quantity", "total", "status",
                    "created_at")
    list_filter = ("status", "ticket_type")
    search_fields = ("reference", "customer_name", "customer_email", "customer_phone")
    inlines = [PaymentInline, TicketInline]
    readonly_fields = [f.name for f in Booking._meta.fields]


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("created_at", "action", "actor", "target", "ip_address")
    list_filter = ("action",)
    readonly_fields = [f.name for f in AuditLog._meta.fields]


admin.site.register(WebhookEvent, type("WebhookAdmin", (ReadOnlyMixin, admin.ModelAdmin), {
    "list_display": ("received_at", "event_type", "event_id"),
    "readonly_fields": ("event_id", "event_type", "payload", "received_at")}))
