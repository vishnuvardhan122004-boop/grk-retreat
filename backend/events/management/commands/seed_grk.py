from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.management.base import BaseCommand

from events.models import FAQ, Event, Inclusion, ProgrammeItem, Rule, TicketType

PH = "PLACEHOLDER - to be confirmed by the organiser."


class Command(BaseCommand):
    help = "Create the GRK Retreat event with editable placeholders (idempotent). Edit everything in /admin/."

    def handle(self, *args, **opts):
        ist = ZoneInfo("Asia/Kolkata")
        event, created = Event.objects.get_or_create(
            slug="grk-retreat-nye-2026",
            defaults=dict(
                name="GRK Retreat New Year's Eve (PLACEHOLDER NAME)",
                tagline="DJ live. Fire camp. Cracker show.",
                description="Ring in the new year at GRK Retreat with live DJ, unlimited food and a cracker show.",
                about_text=PH,
                start_at=datetime(2026, 12, 31, 19, 0, tzinfo=ist),  # time is a placeholder
                venue_name="GRK Retreat", venue_address=PH, min_age=None,
                terms_text=PH, privacy_text=PH, refund_policy_text=PH,
                is_published=True,
            ),
        )
        if not created:
            self.stdout.write("Event already exists; leaving it untouched.")
            return
        for i, (t, d) in enumerate([
            ("DJ live", "Live DJ set."), ("Unlimited food", "Unlimited food."),
            ("Fire camp", "Fire camp."), ("Cracker show", "Cracker show."),
            ("Unlimited welcome drinks and starter snacks", "Welcome drinks and starter snacks."),
        ]):
            Inclusion.objects.create(event=event, kind="standard", text=t, order=i)
            ProgrammeItem.objects.create(event=event, title=t, description=d, order=i)
        TicketType.objects.create(
            event=event, name="General Admission", price=Decimal("699"), total_inventory=100,
            benefits="\n".join(["DJ live", "Unlimited food", "Fire camp", "Cracker show",
                                "Unlimited welcome drinks and starter snacks"]),
            description="PLACEHOLDER inventory of 100 - set the real number in admin.",
        )
        for i, t in enumerate(["Entry requirements", "Age & ID", "Cancellation & refunds", "Venue rules", "Safety"]):
            Rule.objects.create(event=event, title=t, body=PH, order=i)
        for i, q in enumerate(["How do I get my ticket?", "Which payments are accepted?", "Is there an age limit?"]):
            FAQ.objects.create(event=event, question=q, answer=PH, order=i)
        self.stdout.write(self.style.SUCCESS("Seeded GRK Retreat. Visit /admin/ to edit."))
