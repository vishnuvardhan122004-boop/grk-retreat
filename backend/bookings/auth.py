from datetime import timedelta

from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

TOKEN_LIFETIME = timedelta(hours=16)  # one event night; staff sign in again the next day


def token_expired(token) -> bool:
    return timezone.now() - token.created > TOKEN_LIFETIME


class ExpiringTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if token_expired(token):
            token.delete()
            raise AuthenticationFailed("Session expired. Please sign in again.")
        return user, token


COUNTER_GROUP = "counter"


def is_counter(user) -> bool:
    return bool(user and user.is_active and user.groups.filter(name=COUNTER_GROUP).exists())


from rest_framework.permissions import BasePermission  # noqa: E402


class IsSeller(BasePermission):
    """Counter staff, scanner staff and admins may sell offline tickets."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and getattr(u, "is_active", False) and u.is_authenticated
                    and (u.is_staff or u.is_superuser or is_counter(u)))
