from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError, connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from core.models import CloningConstruct
from core.services import cloning
from core.services.preview_revision import review_token


class SubmissionTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="submitter")
        self.token = review_token(self.draft(), self.user)
        prepare = patch.object(cloning, "prepare_cloning_construct", side_effect=self.draft)
        self.prepare = self.enterContext(prepare)

    def draft(self, **kwargs):
        # Isolate persistence from file parsing and preview generation.
        return CloningConstruct(
            name="Example", creator=self.user,
            detail_display_snapshot={"snapshot_sha256": "a" * 64},
        )

    def submit(self, token):
        return cloning.save_cloning_construct(
            user=self.user, preview_token=token, name="Example", description="", preview_data=None,
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_retries_commit_one_record_and_one_grant(self):
        ready = Barrier(2, timeout=15)

        def concurrent_draft(**kwargs):
            ready.wait()
            return self.draft()

        def worker():
            try:
                return self.submit(self.token).pk
            finally:
                connections.close_all()

        self.prepare.side_effect = concurrent_draft
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            ids = [future.result(timeout=30) for future in futures]
        saved = CloningConstruct.objects.get()
        self.assertEqual(ids, [saved.pk, saved.pk])
        self.assertEqual(list(saved.users.all()), [self.user])

    def test_new_review_can_save_identical_content_but_ids_cannot_be_swapped(self):
        new_token = review_token(self.draft(), self.user)
        swapped = new_token.split(".")[0] + "." + self.token.split(".")[1]
        with self.assertRaisesRegex(ValueError, "Run preview again"):
            self.submit(swapped)
        self.assertNotEqual(self.submit(self.token).pk, self.submit(new_token).pk)
        self.assertEqual(CloningConstruct.objects.count(), 2)

    def test_retry_cannot_restore_revoked_access(self):
        saved = self.submit(self.token)
        saved.users.remove(self.user)
        with self.assertRaisesRegex(ValueError, "no longer available"):
            self.submit(self.token)
        self.assertFalse(saved.users.exists())
        self.assertEqual(CloningConstruct.objects.count(), 1)

    def test_unrelated_integrity_error_is_not_a_successful_retry(self):
        with patch.object(cloning, "grant_user_access", side_effect=IntegrityError("grant")):
            with self.assertRaisesRegex(IntegrityError, "grant"):
                self.submit(self.token)
        self.assertFalse(CloningConstruct.objects.exists())
