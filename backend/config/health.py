from django.conf import settings
from django.core.cache import cache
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


class AdminLoginLimitMiddleware:
    """Brute-force guard for the Django admin login form: 10 POSTs per IP per 15 minutes."""
    LIMIT, WINDOW = 10, 15 * 60

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path == f"/{settings.ADMIN_URL}login/":
            from rest_framework.throttling import BaseThrottle

            key = f"adminlogin:{BaseThrottle().get_ident(request)}"
            n = cache.get(key, 0) + 1
            cache.set(key, n, self.WINDOW)
            if n > self.LIMIT:
                return JsonResponse({"detail": "Too many login attempts. Try again in 15 minutes."}, status=429)
        return self.get_response(request)
