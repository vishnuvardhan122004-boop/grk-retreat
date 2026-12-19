from django.db import migrations

ADDRESS = "GRK Retreat, Pulamathi, Hindupur, Andhra Pradesh 515201"


def set_address(apps, schema_editor):
    # Only fills the address while it is still empty or the seeded placeholder; never overwrites an edited one.
    Event = apps.get_model("events", "Event")
    for e in Event.objects.all():
        if not e.venue_address.strip() or "PLACEHOLDER" in e.venue_address.upper():
            e.venue_address = ADDRESS
            e.save(update_fields=["venue_address"])


class Migration(migrations.Migration):
    dependencies = [("events", "0004_venue_map")]
    operations = [migrations.RunPython(set_address, migrations.RunPython.noop)]
