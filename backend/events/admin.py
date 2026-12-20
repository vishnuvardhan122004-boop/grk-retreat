from django.contrib import admin
from django.utils.html import format_html

from .models import FAQ, Event, EventImage, Experience, Inclusion, ProgrammeItem, Rule, TicketType


def thumb(obj):
    if obj.image:
        return format_html('<img src="{}" style="height:60px;border-radius:4px"/>', obj.image.url)
    return "-"


thumb.short_description = "Preview"


class EventImageInline(admin.TabularInline):
    """Upload and order the hero carousel / about / gallery images here."""
    model = EventImage
    extra = 3
    fields = ("image", thumb, "placement", "order", "caption", "alt_text", "is_active")
    readonly_fields = (thumb,)


class ExperienceInline(admin.StackedInline):
    model = Experience
    extra = 0


class ProgrammeInline(admin.TabularInline):
    model = ProgrammeItem
    extra = 0


class InclusionInline(admin.TabularInline):
    model = Inclusion
    extra = 0


class RuleInline(admin.StackedInline):
    model = Rule
    extra = 0


class FAQInline(admin.TabularInline):
    model = FAQ
    extra = 0


class TicketTypeInline(admin.StackedInline):
    model = TicketType
    extra = 0


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("name", "start_at", "venue_name", "is_published")
    list_filter = ("is_published",)
    prepopulated_fields = {"slug": ("name",)}
    inlines = [EventImageInline, TicketTypeInline, ExperienceInline, ProgrammeInline,
               InclusionInline, RuleInline, FAQInline]
    fieldsets = (
        ("Publishing", {"fields": ("is_published", "name", "slug", "tagline")}),
        ("When & where", {"fields": ("start_at", "end_at", "venue_name", "venue_address", "map_embed_url",
                                     "parking_info", "directions", "min_age")}),
        ("Content", {"fields": ("description", "about_text", "hero_video_url")}),
        ("Contact & social", {"fields": ("organizer_name", "contact_phone", "contact_email", "max_tickets_per_person",
                                         "instagram_url", "facebook_url")}),
        ("UPI payments", {"fields": ("upi_id", "upi_payee_name")}),
        ("Pricing rules", {"fields": ("tax_percent", "convenience_fee_percent", "platform_fee_per_ticket")}),
        ("Legal text", {"fields": ("terms_text", "privacy_text")}),
    )


@admin.register(EventImage)
class EventImageAdmin(admin.ModelAdmin):
    list_display = ("__str__", thumb, "event", "placement", "order", "is_active")
    list_editable = ("order", "is_active")
    list_filter = ("placement", "event")
