import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import SeqFeature, SimpleLocation
from Bio.SeqRecord import SeqRecord
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import SequenceFeature, SequenceFile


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

    def local_annotation(self):
        SequenceFeature.objects.create(
            sequence_file=self.source, record_id="first", start=1, end=2, label="Local tag",
            feature_type="custom", created_by=self.owner,
        )

    def test_imported_and_local_annotations_are_distinct_and_searchable(self):
        record = SeqRecord(Seq("AA"), id="first", annotations={"molecule_type": "DNA"})
        record.features.append(SeqFeature(
            SimpleLocation(0, 2), type="misc_feature",
            qualifiers={"label": ["<Imported>"], "note": ["Search me"], "color": ["blue"]},
        ))
        output = StringIO()
        SeqIO.write(record, output, "genbank")
        Path(self.source.file.path).write_text(output.getvalue())
        self.source.file_type = "genbank"
        self.source.save()
        self.local_annotation()
        page = self.client.get(self.url)
        self.assertContains(page, "color")
        self.assertContains(page, "&lt;Imported&gt;")
        self.assertContains(page, "Local tag")
        page = self.client.get(self.url, {"q": "SEARCH", "origin": "imported"})
        self.assertContains(page, "&lt;Imported&gt;")
        self.assertNotContains(page, "Local tag")
        page = self.client.get(self.url, {"origin": "local"})
        self.assertContains(page, "Local tag")
        self.assertNotContains(page, "&lt;Imported&gt;")

    def test_unplaced_imported_feature_is_reported_without_breaking_review(self):
        record = SeqRecord(Seq("AA"), id="first", features=[SeqFeature(location=None)])
        with patch("core.services.file_review.load_sequences", return_value=[record]):
            page = self.client.get(self.url)
        self.assertContains(page, "annotation location (1)")
        self.assertContains(page, "No matching annotations")

    def test_duplicate_ids_do_not_misattribute_local_annotations(self):
        self.local_annotation()
        Path(self.source.file.path).write_bytes(b">first\nAA\n>first\nTT\n")
        page = self.client.get(self.url, {"record": 2})
        self.assertContains(page, "1 duplicate identifier")
        self.assertContains(page, "Local annotations cannot be assigned")
        self.assertNotContains(page, "Local tag")

    def test_session_filter_save_navigation_and_forget(self):
        url = reverse("sequencefile_review_filter", args=[self.source.pk])
        values = {"q": "tag", "origin": "local", "record": "2"}
        self.assertEqual(self.client.get(url).status_code, 405)
        page = self.client.post(url, values | {"action": "save"}, follow=True)
        self.assertContains(page, "Record 2 of 2")
        self.assertContains(page, "Previous record")
        self.assertContains(self.client.get(self.url), "Use saved filter")
        page = self.client.post(url, values | {"action": "forget"}, follow=True)
        self.assertNotContains(page, "Use saved filter")
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(url, values | {"action": "save"}).status_code, 404)

    def test_invalid_record_or_filter_is_rejected(self):
        for data in ({"record": "-1"}, {"record": "3"}, {"origin": "unknown"}, {"q": "x" * 121}):
            with self.subTest(data=data):
                self.assertEqual(self.client.get(self.url, data).status_code, 400)
