from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
import tempfile
from threading import Event
from unittest.mock import patch

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import FeatureLocation, SeqFeature
from Bio.SeqRecord import SeqRecord
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from redis import ConnectionError

from core.models import SequenceFile, SequenceFeature, WorkspaceFileIndex, WorkspaceSearchEntry
from core.services import workspace_cache, workspace_index
from core.services.file_review import ImportUnavailable
from core.services.workspace_catalog import refresh_catalog
from core.services.workspace_search import search_uploads


class WorkspacePersistenceTests(TestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.addCleanup(workspace_index.clear_index)
        self.owner = User.objects.create_user(username="catalog-owner")
        self.source = self.upload("sample", b">alpha\nAA\n>beta\nCCCC\n")
        self.path = Path(self.source.file.path)

    def upload(self, name, data, kind="fasta"):
        return SequenceFile.objects.create(
            name=name, uploaded_by=self.owner, file_type=kind,
            file=SimpleUploadedFile(name, data),
        )

    def feature(self, record, revision=""):
        return SequenceFeature.objects.create(
            sequence_file=self.source, record_id=record, start=1, end=2, strand=1,
            feature_type="custom", label="Local marker", created_by=self.owner, source_revision=revision,
        )

    def test_warm_search_is_batched_across_worker_restarts(self):
        for i in range(24):
            self.upload(f"other-{i}", b">other\nAA\n")
        output = StringIO()
        call_command("index_workspace", stdout=output)
        self.assertIn("Indexed 25", output.getvalue())
        workspace_index.clear_index()
        with patch.object(self.source.file.storage, "open", side_effect=AssertionError):
            with self.assertNumQueries(2):
                result = search_uploads(self.owner, "BETA")
            self.assertEqual(len(result.rows), 1)
            self.assertIn("record=2", result.rows[0]["url"])
            call_command("index_workspace", stdout=output)
            self.assertIn("unchanged 25", output.getvalue())

    def test_only_live_accessible_local_features_match(self):
        catalog, _ = refresh_catalog(self.source.pk)
        header = WorkspaceSearchEntry.objects.get(catalog=catalog, number=2)
        good = self.feature("beta", header.local_revision)
        self.feature("alpha", header.local_revision)
        self.feature("missing")
        self.feature("beta", "obsolete")
        reader = User.objects.create_user(username="catalog-reader")
        self.source.users.add(reader)
        with patch("core.services.workspace_search.refresh_catalog", side_effect=AssertionError):
            hits = search_uploads(reader, "marker").rows
            self.assertEqual(len(hits), 1)
            self.assertIn(f"record=2&tab=annotations&feature=f{good.pk}", hits[0]["url"])
            good.notes = "Editable"
            good.save()
            self.assertEqual(search_uploads(reader, "editable").rows, hits)
            good.delete()
            self.assertFalse(search_uploads(reader, "marker").rows)
            self.source.users.clear()
            self.assertFalse(search_uploads(reader, "alpha").rows)
        self.source.delete()
        self.assertFalse(WorkspaceSearchEntry.objects.exists())

    def test_failed_or_replaced_generation_never_leaks_old_hits(self):
        catalog, _ = refresh_catalog(self.source.pk)
        self.path.write_bytes(b">other\nAA\n>other\nTT\n")
        self.feature("other")
        with patch.object(WorkspaceSearchEntry.objects, "bulk_create", side_effect=ImportUnavailable):
            result = search_uploads(self.owner, "alpha")
            self.assertEqual((result.rows, result.failed), ([], 1))
            self.assertTrue(WorkspaceFileIndex.objects.filter(pk=catalog.pk).exists())
        self.assertFalse(search_uploads(self.owner, "marker").rows)
        self.assertEqual(len(search_uploads(self.owner, "other").rows), 2)
        self.assertFalse(WorkspaceFileIndex.objects.filter(pk=catalog.pk).exists())
        self.path.unlink()
        with self.assertRaises(CommandError):
            call_command("index_workspace", stdout=StringIO(), stderr=StringIO())
        self.assertFalse(search_uploads(self.owner, "other").rows)

    def test_force_reindexes_only_selected_file(self):
        self.upload("second", b">another\nCC\n")
        catalog, _ = refresh_catalog(self.source.pk)
        call_command("index_workspace", "--id", str(self.source.pk), "--force", stdout=StringIO())
        self.assertNotEqual(WorkspaceFileIndex.objects.get().pk, catalog.pk)
        self.assertFalse(search_uploads(self.owner, "alpha", page=10**30).rows)

    def test_bad_text_is_isolated_and_changed_format_invalidates_hits(self):
        self.upload("unreadable", b">invalid\x00metadata\nAA\n")
        result = search_uploads(self.owner, "alpha")
        self.assertEqual((len(result.rows), result.failed), (1, 1))
        SequenceFile.objects.filter(pk=self.source.pk).update(file_type="genbank")
        self.assertFalse(search_uploads(self.owner, "alpha").rows)

    def shared_cache(self):
        self.enterContext(self.settings(WORKSPACE_CACHE_URL="redis://test"))
        client = self.enterContext(patch.object(workspace_cache, "_client")).return_value
        client.get.return_value = None
        return client

    def test_imported_features_survive_cache_and_index_round_trips(self):
        client = self.shared_cache()
        record = SeqRecord(Seq("AAAA"), id="sample", annotations={"molecule_type": "DNA", "topology": "circular"})
        record.features = [SeqFeature(FeatureLocation(0, 3, strand=-1), type="misc_feature",
                                      qualifiers={"label": ["Illustration"], "note": ["Demo"]})]
        data = StringIO()
        SeqIO.write([record], data, "genbank")
        source = self.upload("circle.gb", data.getvalue().encode(), "genbank")
        initial = workspace_index.indexed_upload(source)
        client.get.return_value = bytes(client.set.call_args.args[1])
        self.assertEqual(client.set.call_args.kwargs["ex"], workspace_cache.TTL)
        workspace_index.clear_index()
        with patch.object(workspace_index, "_build", side_effect=AssertionError):
            cached = workspace_index.indexed_upload(source)
            refresh_catalog(source.pk)
        self.assertEqual(cached.records[0].features, initial.records[0].features)
        self.assertEqual(cached.records[0].annotations["topology"], "circular")
        self.assertEqual(cached.records[0].seq[1:4], "AAA")
        workspace_index.clear_index()
        hits = search_uploads(self.owner, "demo").rows
        self.assertEqual(hits[0]["text"], "Illustration")
        self.assertIn("feature=i0", hits[0]["url"])

    def test_cache_failure_corruption_and_size_limit_fall_back_to_source(self):
        client = self.shared_cache()
        original = workspace_index.indexed_upload(self.source)
        raw = bytes(client.set.call_args.args[1])
        client.get.return_value = raw[:-1] + b"X"
        workspace_index.clear_index()
        self.assertEqual(workspace_index.indexed_upload(self.source).records[1].seq[:], "CCCC")
        self.assertEqual(client.set.call_count, 2)
        workspace_index.clear_index()
        client.get.side_effect = client.set.side_effect = ConnectionError()
        self.assertEqual(workspace_index.indexed_upload(self.source).checksum, original.checksum)
        workspace_index.clear_index()
        with patch.object(workspace_cache, "MAX_BYTES", 1):
            self.assertEqual(workspace_index.indexed_upload(self.source).checksum, original.checksum)
        self.assertEqual(client.set.call_count, 3)

    def test_shared_hit_rechecks_digest_for_writes_and_never_grants_access(self):
        client = self.shared_cache()
        with patch.object(workspace_index, "_identity", return_value=(1, 1, 1, 1, 1)):
            workspace_index.indexed_upload(self.source)
            client.get.return_value = bytes(client.set.call_args.args[1])
            workspace_index.clear_index()
            self.path.write_bytes(b">alpha\nAA\n>beta\nTTTT\n")
            fresh = workspace_index.indexed_upload(self.source, verify_bytes=True)
            self.assertEqual(fresh.records[1].seq[:], "TTTT")
        workspace_index.clear_index()
        client.get.reset_mock()
        self.client.force_login(User.objects.create_user(username="unrelated"))
        self.assertEqual(self.client.get(reverse("workspace_file", args=[self.source.pk])).status_code, 404)
        client.get.assert_not_called()


class ConcurrentCatalogTests(TransactionTestCase):
    def test_waiting_builder_reuses_committed_generation(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        source = SequenceFile.objects.create(
            name="sample", uploaded_by=User.objects.create_user(username="index-owner"), file_type="fasta",
            file=SimpleUploadedFile("sample.fa", b">sample\nAA\n"),
        )
        trying_lock = Event()

        def watch(execute, sql, params, many, context):
            if "FOR UPDATE" in sql:
                trying_lock.set()
            return execute(sql, params, many, context)

        def second_worker():
            try:
                with connection.execute_wrapper(watch):
                    return refresh_catalog(source.pk)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                catalog, built = refresh_catalog(source.pk)
                self.assertTrue(built)
                pending = pool.submit(second_worker)
                self.assertTrue(trying_lock.wait(timeout=10))
            self.assertEqual(pending.result(timeout=10), (catalog, False))
