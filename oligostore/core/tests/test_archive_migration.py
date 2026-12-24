from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ArchiveUpgradeTests(TransactionTestCase):
    def test_upgrade_preserves_snapshots_and_only_copies_declared_versions(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old = executor.migrate([("core", "0008_protect_paired_primers")]).apps
        owner = old.get_model("auth", "User").objects.create(username="historical")
        previous = old.get_model("core", "CloningConstruct")
        cases = [
            ({}, None),
            ({"validation_version": 1, "notes": "legacy"}, None),
            ({"review": {"version": 1}, "genbank": "one"}, 1),
            ({"review": {"version": 2}, "genbank": "two", "snapshot_sha256": "hash"}, 2),
            ({"review": {"version": 2}}, 2),
            ({"genbank": "partial"}, 0),
            ({"review": {"version": "2"}}, 0),
            ({"review": {"version": 99}}, 0),
        ]
        keys = [
            previous.objects.create(creator=owner, name="Existing", detail_display_snapshot=data).pk
            for data, _ in cases
        ]
        upgraded = MigrationExecutor(connection).migrate([
            ("core", "0010_construct_archive_version")
        ]).apps
        current = upgraded.get_model("core", "CloningConstruct")
        for pk, (data, expected) in zip(keys, cases):
            with self.subTest(snapshot=data):
                row = current.objects.get(pk=pk)
                self.assertEqual(row.detail_display_snapshot, data)
                self.assertEqual(row.archive_version, expected)
                self.assertIsNone(row.submission_id)
