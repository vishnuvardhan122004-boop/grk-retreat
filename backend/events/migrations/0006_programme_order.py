from django.db import migrations

# Programme in the order the organiser asked for. Existing rows are reused (keeping their
# times, images and descriptions) by matching the old title; anything not listed is left alone.
ORDER = [
    ("Welcome drinks and snacks", ["Soft drinks and snacks", "Welcome drinks and snacks"], "Welcome drinks and starter snacks."),
    ("DJ night", ["DJ live", "DJ night"], "Live DJ set."),
    ("Entertainment programs", ["Entertainment programs"], "Entertainment programs."),
    ("Dinner", ["Unlimited food", "Dinner"], "Unlimited food."),
    ("Fire camp", ["Fire camp"], "Fire camp."),
    ("Cake cutting", ["Cake cutting"], "Cake cutting at midnight."),
    ("Cracker show", ["Cracker show"], "Cracker show."),
]


def reorder(apps, schema_editor):
    Event = apps.get_model("events", "Event")
    Item = apps.get_model("events", "ProgrammeItem")
    for event in Event.objects.filter(slug="grk-retreat-nye-2026"):
        items = list(Item.objects.filter(event=event))
        used = set()
        for pos, (title, old_titles, desc) in enumerate(ORDER):
            row = next((i for i in items if i.pk not in used and i.title in old_titles), None)
            if row is None:
                row = Item(event=event, description=desc)
            else:
                used.add(row.pk)
                if row.title != title and row.description.strip() in ("", row.title + "."):
                    row.description = desc
            row.title, row.order = title, pos
            row.save()
            used.add(row.pk)
        # Rows that are not part of the new list go after it, in their old relative order.
        for n, row in enumerate(i for i in items if i.pk not in used):
            row.order = len(ORDER) + n
            row.save(update_fields=["order"])


class Migration(migrations.Migration):
    dependencies = [("events", "0005_venue_address")]
    operations = [migrations.RunPython(reorder, migrations.RunPython.noop)]
