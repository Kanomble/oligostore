from django.core.management.base import BaseCommand, CommandError

from core.models import PendingFileDeletion
from core.services.file_deletion import clean_up_file


class Command(BaseCommand):
    help = "Retry pending sequence file cleanup after committed deletions."

    def handle(self, *args, **options):
        pending = PendingFileDeletion.objects.order_by("pk").values_list("pk", flat=True)
        failures = sum(not clean_up_file(pk) for pk in pending.iterator())
        if failures:
            raise CommandError(f"{failures} file deletion(s) still pending.")
        self.stdout.write("File cleanup complete.")
