from django.contrib.auth.hashers import check_password, make_password
from django.db import models


class Customer(models.Model):
    """A guest account: mobile number + password. Passwords are stored only as salted hashes."""

    phone = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120)
    email = models.EmailField()
    password = models.CharField(max_length=128)
    failed_logins = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    must_change_password = models.BooleanField(default=False)  # set when an admin issues a temporary password
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.name} ({self.phone})"

    def set_password(self, raw):
        self.password = make_password(raw)

    def check_password(self, raw):
        return check_password(raw, self.password)
