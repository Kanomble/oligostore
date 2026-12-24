import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import SequenceFile, SequenceFeature
from core.services import file_review, workspace_index


class WorkspacePerformanceTests(TestCase):
    def setUp(self):
        workspace_index.clear_index()
        self.addCleanup(workspace_index.clear_index)
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.owner = User.objects.create_user(username="index-owner")
        self.client.force_login(self.owner)
        self.source = self.upload("sample", b">first\nAA\n>last\n" + b"C" * 2_000_000)
        self.view = reverse("workspace_file", args=[self.source.pk])
        self.search = reverse("workspace_search")
        self.path = Path(self.source.file.path)

    def upload(self, name, content):
        return SequenceFile.objects.create(
            name=name, uploaded_by=self.owner, file_type="fasta",
            file=SimpleUploadedFile(name + ".fa", content),
        )

    def test_unchanged_large_file_is_parsed_once_across_views_and_windows(self):
        with patch.object(file_review, "load_sequences", wraps=file_review.load_sequences) as parse:
            page = self.client.get(self.view, {"record": 2})
            data = page.context["data"]
            self.assertLess(len(page.content), 60_000)
            for start in (10000, 501000, 1999401):
                response = self.client.get(data["region"], {
                    "revision": data["revision"], "record": 2, "start": start, "end": start + 599,
                })
                self.assertEqual(response.json(), {"sequence": "C" * 600})
            self.assertEqual(self.client.get(self.view).context["data"]["initial"], "AA")
            hit = self.client.get(self.search, {"term": "last"}).context["page_obj"][0]
            self.assertIn("record=2", hit["url"])
            self.assertEqual(parse.call_count, 1)

    def test_same_size_replacement_and_removal_do_not_serve_old_data(self):
        data = self.client.get(self.view, {"record": 2}).context["data"]
        query = {"revision": data["revision"], "record": 2, "start": 10, "end": 20}
        info = self.path.stat()
        self.path.write_bytes(self.path.read_bytes().replace(b"last", b"next"))
        os.utime(self.path, ns=(info.st_atime_ns, info.st_mtime_ns))
        self.assertEqual(self.client.get(data["region"], query).status_code, 409)
        self.assertFalse(self.client.get(self.search, {"term": "last"}).context["page_obj"])
        self.assertTrue(self.client.get(self.search, {"term": "next"}).context["page_obj"])
        self.path.unlink()
        self.assertEqual(self.client.get(self.view).status_code, 422)
        self.assertFalse(self.client.get(self.search, {"term": "next"}).context["page_obj"])

    def test_search_reaches_older_uploads_and_reuses_warm_index(self):
        for i in range(12):
            self.upload(f"new-{i}", b">different\nAC\n")
        with patch.object(file_review, "load_sequences", wraps=file_review.load_sequences) as parse:
            self.assertContains(self.client.get(self.search, {"term": "last"}), "record=2")
            calls = parse.call_count
            self.assertContains(self.client.get(self.search, {"term": "first"}), "record=1")
            self.assertEqual(parse.call_count, calls)

    def test_search_paginates_matches_and_stops_before_unneeded_uploads(self):
        target = self.upload("inventory", b"".join(f">target-{i}\nAAAA\n".encode() for i in range(25)))
        with patch.object(file_review, "load_sequences", wraps=file_review.load_sequences) as parse:
            page = self.client.get(self.search, {"term": "target"})
            self.assertEqual(len(page.context["page_obj"]), 20)
            self.assertContains(page, "Next matches")
            self.assertEqual(parse.call_count, 1)
            page = self.client.get(self.search, {"term": "target", "page": 2})
            self.assertEqual(len(page.context["page_obj"]), 5)
            self.assertNotContains(page, "Next matches")
            self.assertEqual(parse.call_count, 2)
        reader = User.objects.create_user(username="index-reader")
        target.users.add(reader)
        self.client.force_login(reader)
        self.assertContains(self.client.get(self.search, {"term": "target"}), "target-0")
        target.users.clear()
        self.assertNotContains(self.client.get(self.search, {"term": "target"}), "target-0")

    def test_dense_payload_is_paged_and_checks_revision_and_access(self):
        SequenceFeature.objects.bulk_create([
            SequenceFeature(sequence_file=self.source, record_id="last", start=i+1, end=i+2, strand=1,
                            feature_type="custom", label=f"Marker {i:03d}", created_by=self.owner,
                            notes="long note " * 120)
            for i in range(300)
        ])
        response = self.client.get(self.view, {"record": 2})
        data = response.context["data"]
        self.assertEqual(data["total"], 300)
        self.assertEqual(len(data["features"]), 30)
        self.assertLessEqual(len(data["mapFeatures"]), 150)
        self.assertEqual(data["omitted"], 150)
        self.assertEqual([row["start"] for row in data["mapFeatures"]], list(range(1, 151)))
        self.assertNotIn("notes", data["mapFeatures"][0])
        self.assertLess(len(response.content), 130_000)
        params = dict(record=2, revision=data["revision"], q="Marker 299")
        filtered = self.client.get(data["pages"], params).json()
        self.assertEqual(filtered["count"], 1)
        marker = filtered["features"][0]
        selected = self.client.get(self.view, {"record": 2, "feature": marker["key"]}).context["data"]
        self.assertEqual(selected["page"], 9)
        self.assertEqual(selected["selected"], marker)
        self.assertIn(marker["key"], [row["key"] for row in selected["mapFeatures"]])
        self.assertEqual(len(selected["mapFeatures"]), 150)
        hidden = self.client.get(data["pages"], dict(params, feature=marker["key"], hide='["Custom"]')).json()
        self.assertEqual(hidden["mapFeatures"], [])
        self.assertEqual(self.client.get(data["pages"], dict(params, revision="old")).status_code, 409)
        self.client.force_login(User.objects.create_user(username="restricted"))
        self.assertEqual(self.client.get(data["pages"], params).status_code, 404)

    def test_eviction_keeps_active_readers_alive(self):
        with patch.object(workspace_index, "MAX_UPLOADS", 1):
            original = workspace_index.indexed_upload(self.source)
            fresh = self.upload("next", b">small\nT\n")
            workspace_index.indexed_upload(fresh)
            self.assertEqual(original.records[1].seq[9999:10002], "CCC")
            self.assertIsNot(workspace_index.indexed_upload(self.source), original)

    def test_record_selector_stays_small_and_accepts_exact_identifier(self):
        self.path.write_bytes(b"".join(f">entry-{i}\nT\n".encode() for i in range(5000)))
        page = self.client.get(self.view, {"identifier": "entry-4999"})
        self.assertEqual(page.context["data"]["number"], 5000)
        self.assertContains(page, 'max="5000"')
        self.assertNotContains(page, "entry-4998")
        self.assertLess(len(page.content), 50_000)
        self.assertEqual(self.client.get(self.view, {"identifier": "missing"}).status_code, 422)

    def test_write_rechecks_bytes_even_if_metadata_is_unchanged(self):
        with patch.object(workspace_index, "_identity", return_value=(1, 1, 1, 1, 1)):
            data = self.client.get(self.view, {"record": 2}).context["data"]
            self.path.write_bytes(self.path.read_bytes().replace(b"CC", b"TT"))
            response = self.client.post(reverse("workspace_annotation", args=[self.source.pk]), {
                "record": 2, "record_id": "last", "revision": data["revision"], "action": "create",
                "label": "Stale", "start": 2, "end": 5, "color": "#113355", "strand": 1, "category": "Region",
            })
            self.assertEqual(response.status_code, 409)
            self.assertFalse(SequenceFeature.objects.exists())
