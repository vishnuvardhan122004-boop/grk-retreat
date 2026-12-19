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
                name="GRK Retreat Party",
                tagline="DJ live. Fire camp. Cracker show.",
                description="Ring in the new year at GRK Retreat with live DJ, unlimited food and a cracker show.",
                about_text=PH,
                start_at=datetime(2026, 12, 31, 19, 0, tzinfo=ist),
                end_at=datetime(2027, 1, 1, 1, 0, tzinfo=ist),
                venue_name="GRK Retreat", venue_address="GRK Retreat, Pulamathi, Hindupur, Andhra Pradesh 515201", min_age=None,
                terms_text=PH, privacy_text=PH,
                is_published=True,
            ),
        )
        if not created:
            self.stdout.write("Event already exists; leaving it untouched.")
            return
        for i, (t, d) in enumerate([
            ("DJ live", "Live DJ set."), ("Unlimited food", "Unlimited food."),
            ("Fire camp", "Fire camp."), ("Cracker show", "Cracker show."),
            ("Soft drinks and snacks", "Soft drinks and snacks."),
        ]):
            Inclusion.objects.create(event=event, kind="standard", text=t, order=i)
        for i, (t, d) in enumerate([
            ("Welcome drinks and snacks", "Welcome drinks and starter snacks."), ("DJ night", "Live DJ set."),
            ("Entertainment programs", "Entertainment programs."), ("Dinner", "Unlimited food."),
            ("Fire camp", "Fire camp."), ("Cake cutting", "Cake cutting at midnight."),
            ("Cracker show", "Cracker show."),
        ]):
            ProgrammeItem.objects.create(event=event, title=t, description=d, order=i)
        TicketType.objects.create(
            event=event, name="General Admission", price=Decimal("699"), total_inventory=100,
            benefits="\n".join(["DJ live", "Unlimited food", "Fire camp", "Cracker show",
                                "Soft drinks and snacks"]),
            description="PLACEHOLDER inventory of 100 - set the real number in admin.",
        )
        policy = {
            "Entry policy": "Open to couples and families.",
            "Alcohol": "Alcohol is strictly prohibited.",
            "Safety & security": "The entire premises are under CCTV surveillance with dedicated security.",
        }
        for i, (t, b) in enumerate(policy.items()):
            Rule.objects.create(event=event, title=t, body=b, order=i)
        for i, q in enumerate(["How do I get my ticket?", "Which payments are accepted?", "Who can attend?"]):
            FAQ.objects.create(event=event, question=q, answer=PH, order=i)
        self.stdout.write(self.style.SUCCESS("Seeded GRK Retreat. Visit /admin/ to edit."))
