import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.db import transaction
from django.test import TransactionTestCase
from django.urls import reverse

from core.models import PendingFileDeletion, SequenceFile


class FileDeletionTests(TransactionTestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.user = User.objects.create_user(username="uploader")
        self.client.force_login(self.user)
        self.source = SequenceFile.objects.create(
            name="Source", uploaded_by=self.user, file_type=SequenceFile.FILE_FASTA,
            file=SimpleUploadedFile("source.fa", b"original file"),
        )
        self.path = Path(self.source.file.path)
        self.url = reverse("sequencefile_delete", args=[self.source.pk])

    def test_outer_rollback_preserves_row_bytes_and_discards_cleanup(self):
        with transaction.atomic():
            response = self.client.post(self.url)
            self.assertEqual(response.status_code, 302)
            self.assertFalse(SequenceFile.objects.exists())
            self.assertTrue(PendingFileDeletion.objects.exists())
            self.assertEqual(self.path.read_bytes(), b"original file")
            transaction.set_rollback(True)

        self.source.refresh_from_db()
        self.assertEqual(self.path.read_bytes(), b"original file")
        self.assertFalse(PendingFileDeletion.objects.exists())

    def test_commit_removes_bytes_and_keeps_list_filters(self):
        target = reverse("sequencefile_list") + "?page=2&q=abc"
        response = self.client.post(self.url, {"next": target})
        self.assertRedirects(response, target, fetch_redirect_response=False)
        self.assertFalse(self.path.exists())
        self.assertFalse(PendingFileDeletion.objects.exists())

    def test_failed_cleanup_survives_commit_and_can_be_retried(self):
        with patch.object(self.source.file.storage, "delete", side_effect=OSError), self.assertLogs(
            "core.services.file_deletion", level="WARNING"
        ):
            response = self.client.post(self.url, {"next": "https://example.org/"})
            self.assertRedirects(response, reverse("sequencefile_list"))
            self.assertFalse(SequenceFile.objects.exists())
            self.assertEqual(PendingFileDeletion.objects.get().name, self.source.file.name)
            self.assertTrue(self.path.exists())
            with self.assertRaises(CommandError):
                call_command("retry_file_deletions")

        call_command("retry_file_deletions", stdout=StringIO())
        self.assertFalse(self.path.exists())
        self.assertFalse(PendingFileDeletion.objects.exists())
        call_command("retry_file_deletions", stdout=StringIO())

    def test_other_reference_keeps_file_until_last_deletion(self):
        other = SequenceFile.objects.create(
            name="Alias", uploaded_by=self.user, file_type=self.source.file_type,
            file=self.source.file.name,
        )
        self.client.post(self.url)
        self.assertTrue(self.path.exists())
        self.assertFalse(PendingFileDeletion.objects.exists())
        self.client.post(reverse("sequencefile_delete", args=[other.pk]))
        self.assertFalse(self.path.exists())

    def test_retry_does_not_remove_reused_name(self):
        PendingFileDeletion.objects.create(name=self.source.file.name)
        call_command("retry_file_deletions", stdout=StringIO())
        self.assertFalse(PendingFileDeletion.objects.exists())
        self.assertEqual(self.path.read_bytes(), b"original file")
