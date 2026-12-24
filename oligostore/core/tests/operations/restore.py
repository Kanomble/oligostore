"""Rehearse a consistent database and media backup on the isolated test stack."""
from contextlib import contextmanager
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase
from django.urls import reverse

from core.models import CloningConstruct, PendingFileDeletion, SequenceFile
from core.services.construct_archive import snapshot_checksum
from core.services.workspace_catalog import refresh_catalog
from core.tests.test_assembly import ArchiveFixtureMixin


def manifest(directory):
    return {
        str(path.relative_to(directory)): sha256(path.read_bytes()).hexdigest()
        for path in directory.rglob("*") if path.is_file()
    }


@contextmanager
def restored_database(name):
    # Reconnect the test client and management commands to the restored DB.
    # Close its connection before returning control to Django test teardown.
    connection.close()
    with patch.dict(connection.settings_dict, NAME=name):
        try:
            yield
        finally:
            connection.close()


class BackupRestoreTests(ArchiveFixtureMixin, TransactionTestCase):
    def test_postgres_and_media_round_trip(self):
        db = connection.settings_dict
        self.assertEqual((db["HOST"], db["NAME"]), ("rehearsal-db", "test_postgres"))
        env = dict(os.environ, PGHOST=db["HOST"], PGPORT=str(db["PORT"]),
                   PGUSER=db["USER"], PGPASSWORD=db["PASSWORD"])

        def pg(*args):
            subprocess.run(args, env=env, check=True, timeout=90)

        shared = User.objects.create_user(username="shared")
        denied = User.objects.create_user(username="denied")
        source = SequenceFile.objects.create(
            name="Sample", uploaded_by=self.user, file_type="genbank",
            file=SimpleUploadedFile("source.gb", self.content.encode()),
        )
        source.users.add(shared)
        catalog, _ = refresh_catalog(source.pk)
        self.saved.users.add(shared)
        self.saved.vector_source_type = "sequence_file"
        self.saved.vector_sequence_file = source
        self.saved.vector_template_name = ""
        self.snapshot["review"]["sources"][0]["choice"] = f"sequence_file:{source.pk}"
        self.snapshot["review"]["version"] = self.saved.archive_version = 2
        self.snapshot["snapshot_sha256"] = snapshot_checksum(self.snapshot)
        self.saved.submission_id = uuid4()
        self.saved.save()
        legacy = CloningConstruct.objects.create(name="Historical", creator=self.user)
        pending = PendingFileDeletion.objects.create(name="sequence_files/pending.gb")
        (self.media / pending.name).write_bytes(b"pending cleanup")
        (self.media / "unlinked.txt").write_bytes(b"also preserve unlinked media")

        # All writers are idle while taking this pair of backups.
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        dump = root / "database.dump"
        expected = manifest(self.media)
        pg("pg_dump", "--format=custom", "--file", dump, db["NAME"])
        archive = shutil.make_archive(str(root / "media"), "zip", self.media)
        # Mutate only synthetic originals to detect accidental reads from them.
        Path(source.file.path).write_bytes(b"changed after backup")
        CloningConstruct.objects.filter(pk=self.saved.pk).update(detail_display_snapshot={})
        source.users.clear()

        target = "restore_" + uuid4().hex
        pg("createdb", "--template=template0", target)
        self.addCleanup(pg, "dropdb", target)
        pg("pg_restore", "--single-transaction", "--no-owner", "--dbname", target, dump)
        restored = root / "restored"
        shutil.unpack_archive(archive, restored)
        self.assertEqual(manifest(restored), expected)

        with restored_database(target), self.settings(MEDIA_ROOT=restored):
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_database()")
                self.assertEqual(cursor.fetchone()[0], target)
            call_command("migrate", check_unapplied=True, interactive=False, verbosity=0)
            # Restored media has a new file identity. Refresh once, then reuse it.
            rebuilt, changed = refresh_catalog(source.pk)
            self.assertTrue(changed)
            self.assertEqual(rebuilt.checksum, catalog.checksum)
            self.assertEqual(refresh_catalog(source.pk), (rebuilt, False))
            result = StringIO()
            call_command("check_archives", stdout=result)
            self.assertIn("Verified 1 · Historical without archive 1 · Damaged 0", result.getvalue())
            recovered = CloningConstruct.objects.get(submission_id=self.saved.submission_id)
            self.assertEqual(recovered.detail_display_snapshot, self.snapshot)
            self.assertEqual(recovered.vector_sequence_file_id, source.pk)
            self.assertIsNone(CloningConstruct.objects.get(pk=legacy.pk).archive_version)
            self.assertEqual(PendingFileDeletion.objects.get().name, pending.name)
            review = reverse("sequencefile_review", args=[source.pk])
            self.client.force_login(shared)
            self.assertContains(self.client.get(review), "source.gb")
            self.assertEqual(self.client.get(self.download).content, self.content.encode())
            self.client.force_login(denied)
            for url in (review, self.detail, self.download):
                self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(manifest(restored), expected)
            self.assertGreater(User.objects.create_user(username="after_restore").pk, denied.pk)

        self.assertEqual(CloningConstruct.objects.get(pk=self.saved.pk).detail_display_snapshot, {})
        self.assertNotEqual(manifest(self.media), expected)
