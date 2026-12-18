from django.db import connection
from django.http import JsonResponse


class HealthCheckMiddleware:
    """Answers /healthz before host validation and HTTPS redirect, so the platform's internal health probe
    (which uses its own Host header over plain HTTP) succeeds."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            try:
                connection.ensure_connection()
            except Exception:  # noqa: BLE001
                return JsonResponse({"status": "db_down"}, status=503)
            return JsonResponse({"status": "ok"})
        return self.get_response(request)
