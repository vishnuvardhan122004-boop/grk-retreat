from importlib import import_module

from django.apps import apps
from django.test import TestCase

from events.models import Event, ProgrammeItem


class ProgrammeOrderMigrationTests(TestCase):
    def test_reorders_and_keeps_existing_rows(self):
        from datetime import time
        ev = Event.objects.create(slug="grk-retreat-nye-2026", name="GRK", start_at="2026-12-31T19:00:00+05:30", venue_name="v")
        for i, t in enumerate(["DJ live", "Unlimited food", "Fire camp", "Cracker show", "Soft drinks and snacks"]):
            ProgrammeItem.objects.create(event=ev, title=t, order=i, start_time=time(19 + i) if t == "Fire camp" else None)
        mod = import_module("events.migrations.0006_programme_order")
        mod.reorder(apps, None)
        mod.reorder(apps, None)  # idempotent
        titles = list(ProgrammeItem.objects.filter(event=ev).values_list("title", flat=True))
        self.assertEqual(titles, ["Welcome drinks and snacks", "DJ night", "Entertainment programs", "Dinner",
                                  "Fire camp", "Cake cutting", "Cracker show"])
        self.assertEqual(ProgrammeItem.objects.get(event=ev, title="Fire camp").start_time, time(21))
