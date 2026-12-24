import tempfile
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import SequenceFile


class FileReviewTests(TestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.owner = User.objects.create_user(username="uploader")
        self.reader = User.objects.create_user(username="reader")
        self.client.force_login(self.owner)
        self.original = b">first\nAA\n>second label\nTT\n"
        self.source = SequenceFile.objects.create(
            name="Sample", uploaded_by=self.owner, file_type="fasta",
            file=SimpleUploadedFile("sample.fa", self.original),
        )
        self.url = reverse("sequencefile_review", args=[self.source.pk])

    def test_import_summary_preserves_original(self):
        self.assertContains(self.client.get(reverse("sequencefile_list")), self.url)
        page = self.client.get(self.url)
        self.assertContains(page, "sample.fa")
        self.assertContains(page, "2 records")
        self.assertContains(page, "topology (2)")
        self.assertContains(page, "description (1)")
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(Path(self.source.file.path).read_bytes(), self.original)

    def test_access_rechecked_on_every_request(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.source.users.add(self.reader)
        self.assertContains(self.client.get(self.url), "2 records")
        self.source.users.clear()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_missing_empty_and_invalid_files_do_not_leak_storage_paths(self):
        path = Path(self.source.file.path)
        path.write_bytes(b"")
        self.assertContains(self.client.get(self.url), "No records", status_code=422)
        self.source.file_type = "snapgene"
        self.source.save()
        path.write_bytes(b"invalid")
        for missing in (False, True):
            if missing:
                path.unlink()
            page = self.client.get(self.url)
            self.assertContains(page, "Unable to read", status_code=422)
            self.assertNotContains(page, str(path), status_code=422)
