import warnings

from Bio import BiopythonWarning
from django.core.management.base import BaseCommand, CommandError

from core.models import CloningConstruct
from core.services.construct_archive import ArchiveError, verified_archive


class Command(BaseCommand):
    help = "Check stored construct archives without rebuilding records or reading source files."

    def add_arguments(self, parser):
        parser.add_argument("--id", type=int, dest="record_id", help="Check just this construct.")
        parser.add_argument("--show-ids", action="store_true", help="Print IDs of damaged records.")

    def handle(self, *args, **options):
        rows = CloningConstruct.objects.order_by("pk")
        if options["record_id"] is not None:
            rows = rows.filter(pk=options["record_id"])
        verified = historical = damaged = 0
        # Parser warnings can include private record text. Only report counts
        # and, on explicit request, affected primary keys.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", BiopythonWarning)
            for row in rows.iterator(chunk_size=10):
                try:
                    if verified_archive(row) is None:
                        historical += 1
                    else:
                        verified += 1
                except ArchiveError:
                    damaged += 1
                    if options["show_ids"]:
                        self.stdout.write(f"Archive unavailable for construct #{row.pk}")
        if options["record_id"] is not None and not (verified + historical + damaged):
            raise CommandError("No matching construct.")
        self.stdout.write(f"Verified {verified} · Historical without archive {historical} · Damaged {damaged}")
        if damaged:
            raise CommandError("Archive integrity check failed.")
