from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from . import services


class CustomerAuthentication(BaseAuthentication):
    """`Authorization: Bearer <session>`. Staff keep using `Token` auth; the two never mix."""

    keyword = b"bearer"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != self.keyword:
            return None
        cust = services.customer_from_session(parts[1].decode())
        if cust is None:
            raise AuthenticationFailed("Session expired. Please sign in again.")
        return (_CustomerUser(cust), cust)

    def authenticate_header(self, request):
        return "Bearer"


class _CustomerUser:
    """Minimal user-like wrapper so DRF treats the request as authenticated without being a staff User."""
    is_authenticated = True
    is_staff = False
    is_superuser = False
    is_active = True

    def __init__(self, customer):
        self.customer = customer
        self.pk = self.id = f"customer-{customer.pk}"  # used by DRF for per-user throttle keys
