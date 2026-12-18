from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Event
from .serializers import EventSerializer


class CurrentEventView(APIView):
    """Public event content (published events only). Soonest upcoming, else latest."""

    def get(self, request):
        from django.utils import timezone

        qs = Event.objects.filter(is_published=True)
        event = qs.filter(start_at__gte=timezone.now()).order_by("start_at").first() or qs.first()
        if event is None:
            return Response({"error": {"code": "no_event", "message": "No published event."}}, status=404)
        return Response(EventSerializer(event, context={"request": request}).data)
