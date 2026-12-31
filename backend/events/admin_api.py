"""Content management API used by the /console page. Superusers only; every write is audit-logged."""
from django.db.models import ProtectedError
from rest_framework import serializers, viewsets
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from bookings.models import AuditLog

from .models import FAQ, Event, EventImage, Experience, Inclusion, ProgrammeItem, Rule, TicketType


class IsSuperUser(IsAdminUser):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_active and request.user.is_superuser)


def current_event():
    return Event.objects.order_by("-is_published", "start_at").first()


EVENT_FIELDS = [
    "name", "tagline", "description", "about_text", "start_at", "end_at", "venue_name", "venue_address",
    "map_embed_url", "parking_info", "directions", "contact_phone", "contact_email", "instagram_url",
    "facebook_url", "organizer_name", "hero_video_url", "min_age", "terms_text", "privacy_text",
    "tax_percent", "convenience_fee_percent", "platform_fee", "max_tickets_per_person", "last_entry_at", "is_published",
]


class EventAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = EVENT_FIELDS


class EventAdminView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        return Response(EventAdminSerializer(current_event()).data)

    def patch(self, request):
        ev = current_event()
        s = EventAdminSerializer(ev, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        AuditLog.log("admin.event.update", actor=request.user.username, target=ev.name, fields=sorted(request.data.keys()))
        return Response(s.data)


def _make_serializer(model, fields, extra=None):
    meta = type("Meta", (), {"model": model, "fields": ["id", *fields], "read_only_fields": ["id"]})
    attrs = {"Meta": meta, **(extra or {})}
    return type(f"{model.__name__}AdminSerializer", (serializers.ModelSerializer,), attrs)


class ImageSerializerMixin(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    def get_url(self, obj):
        request = self.context.get("request")
        return request.build_absolute_uri(obj.image.url) if obj.image and request else None


class EventImageAdminSerializer(ImageSerializerMixin):
    is_active = serializers.BooleanField(default=True)  # multipart forms omit unchecked/absent booleans

    class Meta:
        model = EventImage
        fields = ["id", "image", "url", "caption", "alt_text", "placement", "order", "is_active"]
        extra_kwargs = {"image": {"write_only": True, "required": False}}

    def validate_image(self, f):
        if f.size > 8 * 1024 * 1024:
            raise serializers.ValidationError("Image must be under 8 MB.")
        if getattr(f, "content_type", "") not in ("image/jpeg", "image/png", "image/webp"):
            raise serializers.ValidationError("Use a JPG, PNG or WebP image.")
        return f


class ExperienceAdminSerializer(ImageSerializerMixin):
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = Experience
        fields = ["id", "title", "description", "details", "image", "url", "order", "is_active"]
        extra_kwargs = {"image": {"write_only": True, "required": False}}


class ProgrammeAdminSerializer(ImageSerializerMixin):
    class Meta:
        model = ProgrammeItem
        fields = ["id", "title", "description", "start_time", "end_time", "image", "url", "order"]
        extra_kwargs = {"image": {"write_only": True, "required": False}}


class TicketAdminSerializer(serializers.ModelSerializer):
    sold = serializers.SerializerMethodField()
    available = serializers.SerializerMethodField()
    offline_sold = serializers.SerializerMethodField()
    offline_available = serializers.SerializerMethodField()

    class Meta:
        model = TicketType
        fields = ["id", "name", "description", "benefits", "price", "total_inventory", "sold", "available",
                  "offline_inventory", "offline_sold", "offline_available",
                  "min_per_booking", "max_per_booking", "sale_starts_at", "sale_ends_at", "is_active", "order"]
        read_only_fields = ["id", "sold", "available", "offline_sold", "offline_available"]

    def get_sold(self, obj):
        return obj.sold_or_held()

    def get_available(self, obj):
        return obj.available()

    def get_offline_sold(self, obj):
        return obj.sold_or_held(channel="offline")

    def get_offline_available(self, obj):
        return obj.offline_available()

    def validate(self, attrs):
        inv = attrs.get("total_inventory")
        if inv is not None and self.instance and inv < self.instance.sold_or_held():
            raise serializers.ValidationError(
                {"total_inventory": f"{self.instance.sold_or_held()} already sold or held; cannot go lower."})
        off = attrs.get("offline_inventory")
        if off is not None and self.instance and off < self.instance.sold_or_held(channel="offline"):
            raise serializers.ValidationError(
                {"offline_inventory": f"{self.instance.sold_or_held(channel='offline')} already sold at the counter."})
        lo = attrs.get("min_per_booking", getattr(self.instance, "min_per_booking", 1))
        hi = attrs.get("max_per_booking", getattr(self.instance, "max_per_booking", 10))
        if lo > hi:
            raise serializers.ValidationError({"max_per_booking": "Must be at least the minimum."})
        return attrs


SERIALIZERS = {
    "images": (EventImage, EventImageAdminSerializer),
    "experiences": (Experience, ExperienceAdminSerializer),
    "programme": (ProgrammeItem, ProgrammeAdminSerializer),
    "tickets": (TicketType, TicketAdminSerializer),
    "inclusions": (Inclusion, _make_serializer(Inclusion, ["kind", "text", "order"])),
    "rules": (Rule, _make_serializer(Rule, ["title", "body", "order"])),
    "faqs": (FAQ, _make_serializer(FAQ, ["question", "answer", "order"])),
}


class ContentViewSet(viewsets.ModelViewSet):
    permission_classes = [IsSuperUser]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    resource = ""
    pagination_class = None

    def get_queryset(self):
        return self.queryset.filter(event=current_event())

    def perform_create(self, serializer):
        obj = serializer.save(event=current_event())
        AuditLog.log(f"admin.{self.resource}.create", actor=self.request.user.username, target=str(obj.pk))

    def perform_update(self, serializer):
        obj = serializer.save()
        AuditLog.log(f"admin.{self.resource}.update", actor=self.request.user.username, target=str(obj.pk),
                     fields=sorted(self.request.data.keys()))

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        try:
            obj.delete()
        except ProtectedError:
            return Response({"error": {"code": "in_use", "message": "This has bookings. Hide it instead of deleting."}},
                            status=409)
        AuditLog.log(f"admin.{self.resource}.delete", actor=request.user.username, target=str(kwargs.get("pk")))
        return Response(status=204)


def make_viewset(name):
    model, ser = SERIALIZERS[name]
    return type(f"{name.title()}ViewSet", (ContentViewSet,),
                {"queryset": model.objects.all(), "serializer_class": ser, "resource": name})
