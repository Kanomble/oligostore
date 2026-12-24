from django.core.management.base import BaseCommand, CommandError

from core.models import SequenceFile
from core.services.file_review import ImportUnavailable
from core.services.workspace_catalog import current_catalog, refresh_catalog, source_stamp


class Command(BaseCommand):
    help = "Index new or changed workspace uploads without modifying files or annotations."

    def add_arguments(self, parser):
        parser.add_argument("--id", type=int, dest="source_id", help="Limit indexing to one upload.")
        parser.add_argument("--force", action="store_true", help="Reparse even unchanged uploads.")

    def handle(self, *args, **options):
        sources = SequenceFile.objects.select_related("workspace_index").order_by("pk")
        if options["source_id"] is not None:
            sources = sources.filter(pk=options["source_id"])
        rebuilt = unchanged = failed = 0
        for source in sources.iterator(chunk_size=100):
            try:
                if not options["force"] and current_catalog(source, source_stamp(source)):
                    unchanged += 1
                    continue
                _, changed = refresh_catalog(source.pk, force=options["force"])
                rebuilt += int(changed)
                unchanged += int(not changed)
            except ImportUnavailable:
                failed += 1
                self.stderr.write(f"Unavailable upload #{source.pk}")
        self.stdout.write(f"Indexed {rebuilt}, unchanged {unchanged}, unavailable {failed}")
        if failed:
            raise CommandError("Some uploads could not be indexed.")
        if options["source_id"] is not None and not (rebuilt or unchanged):
            raise CommandError("No matching upload.")
