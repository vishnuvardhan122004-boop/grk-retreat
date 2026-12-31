from decimal import Decimal

import io

from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def shrink(field, max_side=1920):
    """Downscale big uploads (phone photos are often 8 MB+) so the site stays fast on mobile data."""
    from PIL import Image, ImageOps

    if not field or getattr(field, "_committed", True):
        return
    img = ImageOps.exif_transpose(Image.open(field.file))
    if max(img.size) <= max_side and (field.name or "").lower().endswith((".jpg", ".jpeg", ".webp")):
        field.file.seek(0)
        return
    img.thumbnail((max_side, max_side))
    has_alpha = img.mode in ("RGBA", "LA", "P")
    buf = io.BytesIO()
    if has_alpha:
        img.convert("RGBA").save(buf, "WEBP", quality=85)
        ext = "webp"
    else:
        img.convert("RGB").save(buf, "JPEG", quality=84, optimize=True, progressive=True)
        ext = "jpg"
    base = (field.name or "image").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    field.save(f"{base}.{ext}", ContentFile(buf.getvalue()), save=False)


class Event(models.Model):
    """Everything the public site shows. All of it is editable from the Django admin."""

    name = models.CharField(max_length=160, help_text="PLACEHOLDER until the final event name is supplied.")
    slug = models.SlugField(unique=True)
    tagline = models.CharField(max_length=240, blank=True)
    description = models.TextField(blank=True)
    about_text = models.TextField(blank=True, help_text="Editorial 'About the event' copy.")
    start_at = models.DateTimeField(help_text="Event start (IST).")
    end_at = models.DateTimeField(null=True, blank=True)
    venue_name = models.CharField(max_length=160, default="GRK Retreat")
    venue_address = models.TextField(blank=True, help_text="PLACEHOLDER until the full address is supplied.")
    map_embed_url = models.URLField(max_length=1000, blank=True, help_text="Google Maps embed URL.")
    parking_info = models.TextField(blank=True)
    directions = models.TextField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    upi_id = models.CharField(max_length=80, blank=True, help_text="Your UPI ID, e.g. name@bank. Used when payment mode is UPI.")
    upi_payee_name = models.CharField(max_length=80, blank=True, help_text="Name shown in the guest's UPI app.")
    max_tickets_per_person = models.PositiveSmallIntegerField(
        default=10, help_text="Most tickets one mobile number / email can hold in total (paid + unpaid holds). 0 = no limit.")
    contact_email = models.EmailField(blank=True)
    instagram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    organizer_name = models.CharField(max_length=160, blank=True)
    hero_video_url = models.URLField(blank=True)
    min_age = models.PositiveSmallIntegerField(null=True, blank=True)
    terms_text = models.TextField(blank=True, help_text="Terms & conditions shown before payment.")
    privacy_text = models.TextField(blank=True)
    tax_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="GST % added on top of ticket price. 0 = prices are tax inclusive.",
    )
    convenience_fee_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    platform_fee = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal("40"), validators=[MinValueValidator(0)],
        help_text="Flat platform fee in rupees added once per online booking, whatever the number of tickets (not at the counter).",
    )
    last_entry_at = models.DateTimeField(
        null=True, blank=True, help_text="The gate scanner stops admitting guests after this time (IST). Blank = no limit.")
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-start_at"]

    def __str__(self):
        return self.name


class EventImage(models.Model):
    """Images shown in the hero carousel, about section and gallery. Reorder from admin."""

    class Placement(models.TextChoices):
        HERO = "hero", "Hero carousel"
        ABOUT = "about", "About section"
        GALLERY = "gallery", "Gallery"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="event_images/")
    caption = models.CharField(max_length=200, blank=True)
    alt_text = models.CharField(max_length=200, blank=True)
    placement = models.CharField(max_length=10, choices=Placement.choices, default=Placement.GALLERY)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["placement", "order", "id"]

    def save(self, *args, **kwargs):
        shrink(self.image)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_placement_display()} #{self.order}"


class Experience(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="experiences")
    title = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    details = models.CharField(max_length=240, blank=True)
    image = models.ImageField(upload_to="experiences/", blank=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def save(self, *args, **kwargs):
        shrink(self.image)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class ProgrammeItem(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="programme")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    image = models.ImageField(upload_to="programme/", blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "start_time", "id"]

    def __str__(self):
        return self.title


class Inclusion(models.Model):
    class Kind(models.TextChoices):
        STANDARD = "standard", "Standard inclusion"
        PREMIUM = "premium", "Premium inclusion"
        ADDON = "addon", "Optional paid add-on"
        EXCLUSION = "exclusion", "Exclusion"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="inclusions")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.STANDARD)
    text = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["kind", "order", "id"]

    def __str__(self):
        return self.text


class Rule(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="rules")
    title = models.CharField(max_length=120)
    body = models.TextField(help_text="Mark unfinished text clearly as PLACEHOLDER.")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class FAQ(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="faqs")
    question = models.CharField(max_length=240)
    answer = models.TextField()
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "FAQ"

    def __str__(self):
        return self.question


class TicketType(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="ticket_types")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    benefits = models.TextField(blank=True, help_text="One benefit per line.")
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("1"))],
                                help_text="INR per ticket, before any tax/fee configured on the event.")
    total_inventory = models.PositiveIntegerField(verbose_name="online tickets",
                                                  help_text="Maximum tickets that can be sold online.")
    offline_inventory = models.PositiveIntegerField(default=0, help_text="Maximum tickets sold at the counter (cash/UPI).")
    min_per_booking = models.PositiveSmallIntegerField(default=1)
    max_per_booking = models.PositiveSmallIntegerField(default=10)
    sale_starts_at = models.DateTimeField(null=True, blank=True)
    sale_ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.name} (₹{self.price})"

    def on_sale(self, now=None):
        now = now or timezone.now()
        if not self.is_active or not self.event.is_published:
            return False
        if self.sale_starts_at and now < self.sale_starts_at:
            return False
        if self.sale_ends_at and now > self.sale_ends_at:
            return False
        return True

    def sold_or_held(self, now=None, channel="online"):
        """Tickets paid for, plus (online only) unexpired unpaid holds."""
        from bookings.models import Booking

        now = now or timezone.now()
        qs = Booking.objects.filter(ticket_type=self, channel=channel)
        total = qs.filter(status=Booking.Status.PAID).aggregate(s=models.Sum("quantity"))["s"] or 0
        if channel == "online":
            total += qs.filter(status=Booking.Status.PENDING, expires_at__gt=now).aggregate(
                s=models.Sum("quantity"))["s"] or 0
        return total

    def available(self, now=None):
        return max(self.total_inventory - self.sold_or_held(now), 0)

    def offline_available(self):
        return max(self.offline_inventory - self.sold_or_held(channel="offline"), 0)
