import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.db import transaction
from django.db.models import ProtectedError
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from core.models import (
    CloningConstruct, PCRProduct, PendingFileDeletion, Primer, PrimerPair,
    SequenceFeature, SequenceFile,
)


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


class SourceRetentionTests(TestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.owner = User.objects.create_user(username="owner")
        self.other = User.objects.create_user(username="private-user")
        self.client.force_login(self.owner)
        self.source = SequenceFile.objects.create(
            name="Source", uploaded_by=self.owner, file_type=SequenceFile.FILE_FASTA,
            file=SimpleUploadedFile("source.fa", b"original file"),
        )
        self.source.users.add(self.other)
        self.file_url = reverse("sequencefile_delete", args=[self.source.pk])

    def save_construct(self, role, kind, source, snapshot):
        return CloningConstruct.objects.create(
            creator=self.other, name="Private construct", detail_display_snapshot=snapshot,
            **{f"{role}_source_type": kind, f"{role}_{kind}": source},
        )

    def assert_blocked(self, url, list_name):
        before = self.client.get(reverse(list_name))
        self.assertNotContains(before, url)
        self.assertContains(before, "Deletion blocked")
        response = self.client.post(url, follow=True)
        self.assertContains(response, "Cannot delete")
        for secret in ("Private construct", "private-user", "secret archive"):
            self.assertNotContains(response, secret)
        self.source.refresh_from_db()
        self.assertEqual(Path(self.source.file.path).read_bytes(), b"original file")
        self.assertFalse(PendingFileDeletion.objects.exists())

    def test_both_direct_roles_protect_archived_and_legacy_rows(self):
        for role, snapshot in (("insert", {}), ("vector", {"archive": "secret archive"})):
            with self.subTest(role=role):
                record = self.save_construct(role, "sequence_file", self.source, snapshot)
                self.assert_blocked(self.file_url, "sequencefile_list")
                with self.assertRaises(ProtectedError):
                    SequenceFile.objects.filter(pk=self.source.pk).delete()
                record.refresh_from_db()
                self.assertEqual(record.detail_display_snapshot, snapshot)
                record.delete()
        self.assertContains(self.client.get(reverse("sequencefile_list")), self.file_url)

    def test_parent_file_and_both_product_roles_are_protected(self):
        product = PCRProduct.objects.create(
            name="Product", creator=self.owner, sequence_file=self.source,
            start=1, end=2, record_id="sample",
        )
        product.users.add(self.other)
        url = reverse("pcrproduct_delete", args=[product.pk])
        for role in ("vector", "insert"):
            with self.subTest(role=role):
                record = self.save_construct(role, "pcr_product", product, {})
                self.assert_blocked(self.file_url, "sequencefile_list")
                self.assert_blocked(url, "pcrproduct_list")
                detail = self.client.get(reverse("pcrproduct_detail", args=[product.pk]))
                self.assertNotContains(detail, url)
                self.assertContains(detail, "Deletion blocked")
                with self.assertRaises(ProtectedError):
                    product.delete()
                record.refresh_from_db()
                product.refresh_from_db()
                record.delete()
        self.assertRedirects(self.client.post(url), reverse("pcrproduct_list"))
        self.assertContains(self.client.get(reverse("sequencefile_list")), self.file_url)

    def test_file_cannot_cascade_into_another_owners_product(self):
        product = PCRProduct.objects.create(
            name="Hidden product", creator=self.other, sequence_file=self.source,
            start=1, end=2, record_id="sample",
        )
        self.assert_blocked(self.file_url, "sequencefile_list")
        self.assertNotContains(self.client.get(reverse("sequencefile_list")), product.name)
        product.refresh_from_db()


class PrimerDeletionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="primer-owner")
        self.other = User.objects.create_user(username="other-owner")
        self.client.force_login(self.owner)
        self.first = self.create_primer("First")
        self.second = self.create_primer("Second")

    def create_primer(self, name):
        primer = Primer.objects.create(creator=self.owner, primer_name=name, sequence="A")
        primer.users.add(self.owner)
        return primer

    def create_pair(self, owner):
        pair = PrimerPair.objects.create(
            name="Private pair", creator=owner,
            forward_primer=self.first, reverse_primer=self.second,
        )
        pair.users.add(owner)
        return pair

    def check_delete_permissions(self, obj, prefix):
        client = Client(enforce_csrf_checks=True)
        url = reverse(f"{prefix}_delete", args=[obj.pk])
        listing = reverse(f"{prefix}_list")
        client.force_login(self.other)
        obj.users.add(self.other)
        shared = client.get(listing)
        self.assertNotContains(shared, url)
        if prefix == "primer":
            self.assertNotContains(shared, reverse("delete_selected_primers"))
        data = {"csrfmiddlewaretoken": str(shared.context["csrf_token"])}
        self.assertEqual(client.post(url, data).status_code, 404)
        obj.refresh_from_db()

        client.force_login(self.owner)
        page = client.get(listing)
        self.assertContains(page, f'formaction="{url}"')
        self.assertNotContains(page, f'href="{url}"')
        for request in (client.get, client.head):
            self.assertEqual(request(url).status_code, 405)
            obj.refresh_from_db()
        self.assertEqual(client.post(url).status_code, 403)
        obj.refresh_from_db()
        data = {"csrfmiddlewaretoken": str(page.context["csrf_token"])}
        self.assertRedirects(client.post(url, data), listing)
        self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_primer_requires_owner_post_and_csrf(self):
        self.check_delete_permissions(self.first, "primer")

    def test_pair_requires_owner_post_and_csrf(self):
        self.check_delete_permissions(self.create_pair(self.owner), "primerpair")

    def test_private_pair_blocks_both_roles_and_bulk_without_partial_deletion(self):
        pair = self.create_pair(self.other)
        for primer in (self.first, self.second):
            url = reverse("primer_delete", args=[primer.pk])
            response = self.client.post(url, follow=True)
            self.assertContains(response, "Cannot delete")
            self.assertNotContains(response, pair.name)
            self.assertNotContains(response, url)
            primer.refresh_from_db()
        free = self.create_primer("Unpaired")
        response = self.client.post(
            reverse("delete_selected_primers"), {"primer_ids": [free.pk, self.second.pk]},
            follow=True,
        )
        self.assertContains(response, "No primers were deleted")
        free.refresh_from_db()
        self.second.refresh_from_db()
        pair.refresh_from_db()

    def test_linear_view_keeps_feature_when_primer_deletion_is_blocked(self):
        pair = self.create_pair(self.other)
        source = SequenceFile.objects.create(
            name="Source", uploaded_by=self.owner, file_type="fasta", file="source.fa",
        )
        feature = SequenceFeature.objects.create(
            sequence_file=source, primer=self.first, record_id="one",
            start=1, end=2, label="Feature", created_by=self.owner,
        )
        response = self.client.post(
            reverse("sequencefile_linear_delete_primer", args=[source.pk]),
            {"feature_id": feature.pk, "delete_primer": True}, content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertNotIn(pair.name, response.json()["error"])
        feature.refresh_from_db()
        self.assertEqual(feature.primer_id, self.first.pk)
        pair.refresh_from_db()
