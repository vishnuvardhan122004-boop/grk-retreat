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
