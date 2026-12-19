from django.db import models


class Customer(models.Model):
    """A guest who signed in with Google. The phone number only counts once verified by SMS code."""

    google_sub = models.CharField(max_length=64, unique=True)
    email = models.EmailField()
    name = models.CharField(max_length=120, blank=True)
    picture = models.URLField(max_length=500, blank=True)
    phone = models.CharField(max_length=15, blank=True)
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_login_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.email

    @property
    def phone_verified(self):
        return bool(self.phone and self.phone_verified_at)


class PhoneOTP(models.Model):
    """One row per SMS sent. Only a keyed hash of the code is stored."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="otps")
    phone = models.CharField(max_length=15, db_index=True)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
