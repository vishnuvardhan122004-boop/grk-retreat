from django.db import migrations, models


def wipe_old_google_accounts(apps, schema_editor):
    # Google/OTP accounts never went live; bookings keep their own copy of name/phone/email (FK is SET_NULL).
    apps.get_model("accounts", "Customer").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial"), ("bookings", "0003_booking_customer")]

    operations = [
        migrations.RunPython(wipe_old_google_accounts, migrations.RunPython.noop),
        migrations.DeleteModel(name="PhoneOTP"),
        migrations.RemoveField(model_name="customer", name="google_sub"),
        migrations.RemoveField(model_name="customer", name="picture"),
        migrations.RemoveField(model_name="customer", name="phone_verified_at"),
        migrations.AddField(model_name="customer", name="password",
                            field=models.CharField(default="!", max_length=128), preserve_default=False),
        migrations.AddField(model_name="customer", name="failed_logins",
                            field=models.PositiveSmallIntegerField(default=0)),
        migrations.AddField(model_name="customer", name="locked_until",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="customer", name="must_change_password",
                            field=models.BooleanField(default=False)),
        migrations.AlterField(model_name="customer", name="phone",
                              field=models.CharField(max_length=10, unique=True)),
        migrations.AlterField(model_name="customer", name="name", field=models.CharField(max_length=120)),
    ]
