from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models.signals import pre_save
from django.dispatch import receiver

MAX_ADMINS = 3


@receiver(pre_save, sender=get_user_model())
def cap_admin_accounts(sender, instance, **kwargs):
    """Hard limit of 3 admin (superuser) accounts, whichever way an account is created or promoted."""
    if not instance.is_superuser:
        return
    others = sender.objects.filter(is_superuser=True).exclude(pk=instance.pk).count()
    if others >= MAX_ADMINS:
        raise ValidationError(f"At most {MAX_ADMINS} admin accounts are allowed.")
