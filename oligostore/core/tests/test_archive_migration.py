from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ArchiveUpgradeTests(TransactionTestCase):
    def test_workspace_upgrade_retains_old_features_projects_and_archives(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old = executor.migrate([("core", "0010_construct_archive_version")]).apps
        owner = old.get_model("auth", "User").objects.create(username="upgrade-owner")
        project = old.get_model("core", "Project").objects.create(name="Project", creator=owner)
        source = old.get_model("core", "SequenceFile").objects.create(
            name="Upload", file="sequence_files/history.fa", uploaded_by=owner, file_type="fasta",
        )
        project.sequence_files.add(source)
        primer = old.get_model("core", "Primer").objects.create(creator=owner, primer_name="Stored")
        annotation = old.get_model("core", "SequenceFeature").objects.create(
            created_by=owner, sequence_file=source, record_id="one", label="Existing",
            start=1, end=2, strand=-1, primer=primer,
        )
        saved = old.get_model("core", "CloningConstruct").objects.create(
            creator=owner, name="Existing", archive_version=2, detail_display_snapshot={"preserve": "as-is"},
        )
        current = MigrationExecutor(connection).migrate([("core", "0011_workspace")]).apps
        upgraded = current.get_model("core", "Project").objects.get(pk=project.pk)
        self.assertEqual(upgraded.sequence_files.get().pk, source.pk)
        self.assertFalse(upgraded.constructs.exists())
        self.assertFalse(upgraded.primers.exists())
        row = current.get_model("core", "SequenceFeature").objects.get(pk=annotation.pk)
        self.assertEqual((row.primer_id, row.strand, row.label, row.source_revision),
                         (primer.pk, -1, "Existing", ""))
        row = current.get_model("core", "CloningConstruct").objects.get(pk=saved.pk)
        self.assertEqual(row.detail_display_snapshot, saved.detail_display_snapshot)
        self.assertFalse(current.get_model("core", "WorkspaceEvent").objects.exists())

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
