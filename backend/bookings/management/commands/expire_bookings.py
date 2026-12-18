from django.core.management.base import BaseCommand

from bookings.services import expire_stale_bookings


class Command(BaseCommand):
    help = "Release inventory held by unpaid bookings past their expiry. Run every minute via cron."

    def handle(self, *args, **opts):
        self.stdout.write(f"Expired {expire_stale_bookings()} booking(s)")
