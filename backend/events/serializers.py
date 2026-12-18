from rest_framework import serializers

from .models import FAQ, Event, EventImage, Experience, Inclusion, ProgrammeItem, Rule, TicketType


class _Abs(serializers.Serializer):
    def _url(self, f):
        if not f:
            return None
        request = self.context.get("request")
        return request.build_absolute_uri(f.url) if request else f.url


class EventImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = EventImage
        fields = ["id", "url", "caption", "alt_text", "placement", "order"]

    def get_url(self, obj):
        return _Abs(context=self.context)._url(obj.image)


class ExperienceSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = Experience
        fields = ["id", "title", "description", "details", "image"]

    def get_image(self, obj):
        return _Abs(context=self.context)._url(obj.image)


class ProgrammeSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()

    class Meta:
        model = ProgrammeItem
        fields = ["id", "title", "description", "start_time", "end_time", "image"]

    def get_image(self, obj):
        return _Abs(context=self.context)._url(obj.image)


class InclusionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Inclusion
        fields = ["id", "kind", "text"]


class RuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rule
        fields = ["id", "title", "body"]


class FAQSerializer(serializers.ModelSerializer):
    class Meta:
        model = FAQ
        fields = ["id", "question", "answer"]


class TicketTypeSerializer(serializers.ModelSerializer):
    benefits = serializers.SerializerMethodField()
    available = serializers.SerializerMethodField()
    on_sale = serializers.SerializerMethodField()

    class Meta:
        model = TicketType
        fields = ["id", "name", "description", "benefits", "price", "available", "on_sale",
                  "min_per_booking", "max_per_booking", "sale_starts_at", "sale_ends_at"]

    def get_benefits(self, obj):
        return [b.strip() for b in obj.benefits.splitlines() if b.strip()]

    def get_available(self, obj):
        return obj.available()

    def get_on_sale(self, obj):
        return obj.on_sale()


class EventSerializer(serializers.ModelSerializer):
    images = serializers.SerializerMethodField()
    experiences = serializers.SerializerMethodField()
    programme = ProgrammeSerializer(many=True)
    inclusions = InclusionSerializer(many=True)
    rules = RuleSerializer(many=True)
    faqs = FAQSerializer(many=True)
    ticket_types = serializers.SerializerMethodField()

    class Meta:
        model = Event
        exclude = ["is_published", "created_at", "updated_at"]

    def get_images(self, obj):
        return EventImageSerializer(obj.images.filter(is_active=True), many=True, context=self.context).data

    def get_experiences(self, obj):
        return ExperienceSerializer(obj.experiences.filter(is_active=True), many=True, context=self.context).data

    def get_ticket_types(self, obj):
        return TicketTypeSerializer(obj.ticket_types.filter(is_active=True), many=True).data
