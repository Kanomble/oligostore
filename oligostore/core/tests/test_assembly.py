import tempfile
from hashlib import sha256
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
from Bio.SeqFeature import FeatureLocation, SeqFeature

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.urls import reverse

from core.models import CloningConstruct, PCRProduct, SequenceFile
from core.services import cloning, cloning_exports
from core.services.construct_archive import snapshot_checksum


class UnsupportedPreviewTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=media.name))
        self.user = User.objects.create_user(username="reviewer")
        self.client.force_login(self.user)
        self.vector = self.upload("vec", "GAATTCACCCCGGATCC")
        self.insert = self.upload("ins", "ATGCATGC")
        self.url = reverse("cloning_construct_create")
        self.data = {
            "name": "Unverified",
            "vector_asset": f"sequence_file:{self.vector.pk}:vec",
            "insert_asset": f"sequence_file:{self.insert.pk}:ins",
            "assembly_strategy": CloningConstruct.STRATEGY_RESTRICTION_LIGATION,
            "left_enzyme": "EcoRI",
            "right_enzyme": "BamHI",
        }

    def upload(self, name, sequence):
        source = SequenceFile.objects.create(
            name=name, uploaded_by=self.user, file_type=SequenceFile.FILE_FASTA,
            file=SimpleUploadedFile(f"{name}.fasta", f">{name}\n{sequence}".encode()),
        )
        source.users.add(self.user)
        return source

    def test_preview_has_diagnostic_and_no_product_or_save_form(self):
        response = self.client.post(self.url, self.data | {"step": "preview"})
        preview = response.context["preview_data"]
        self.assertFalse(preview.is_valid)
        self.assertEqual(preview.diagnostic, cloning.ValidationDiagnostic.MISSING_JUNCTION_EVIDENCE)
        self.assertEqual((preview.assembled_sequence, preview.assembled_length), ("", 0))
        self.assertContains(response, "Unsupported")
        self.assertNotContains(response, "data-cloning-save-form")
        with self.assertRaises(ValueError):
            cloning.save_cloning_construct(
                name="Forged", description="", user=self.user,
                preview_data=replace(preview, is_valid=True, diagnostic=None, assembled_sequence="AAAA"),
            )
        self.assertFalse(CloningConstruct.objects.exists())

    def test_bad_inputs_do_not_produce_results(self):
        for value in ("", " ", "???", "N", None):
            with self.subTest(value=value):
                result = cloning.RestrictionLigationStrategy("EcoRI", "BamHI").validate(
                    vector_sequence="GAATTCACCCCGGATCC", insert_sequence=value,
                )
                self.assertFalse(result.is_valid)
                self.assertEqual(result.diagnostic, cloning.ValidationDiagnostic.INVALID_SEQUENCE)
                self.assertFalse(result.assembled_sequence)

    def test_direct_save_ignores_forged_validation_and_legacy_fields(self):
        response = self.client.post(self.url, self.data | {
            "step": "save", "is_valid": "1", "assembled_sequence": "AAAA",
            "legacy": "1", "historical_sequence": "GATGCATGCGATCC",
        })
        self.assertFalse(CloningConstruct.objects.exists())
        self.assertContains(response, "Resolve the cloning validation messages")
        self.assertNotContains(response, "Save Construct")

    def test_conflicting_scalar_inputs_and_unknown_strategy_are_visible_errors(self):
        for overrides, message in (
            ({"left_enzyme": ["BamHI", "EcoRI"]}, "Conflicting form values"),
            ({"assembly_strategy": "unknown"}, "Select a valid choice"),
            ({"selected_enzymes": ["unknown"]}, "Select a valid choice"),
        ):
            with self.subTest(overrides=overrides):
                response = self.client.post(self.url, self.data | {"step": "preview"} | overrides)
                self.assertContains(response, message)
                self.assertIsNone(response.context["preview_data"])
                self.assertNotContains(response, "data-cloning-save-form")
        self.assertFalse(CloningConstruct.objects.exists())

    def test_choice_is_bound_to_source_and_role(self):
        data = self.data | {"step": "preview", "right_enzyme": self.data["left_enzyme"]}
        response = self.client.post(self.url, data)
        field = response.context["assembly_form"].fields["vector_fragment_index"]
        key = next(iter(field.indices))
        other = self.upload("other", "GAATTCACCCCGGATCC")
        for overrides in (
            {"vector_fragment_index": "1"},
            {"insert_fragment_index": key},
            {"vector_fragment_index": key, "vector_asset": f"sequence_file:{other.pk}:other"},
        ):
            with self.subTest(overrides=overrides):
                rejected = self.client.post(self.url, data | overrides)
                self.assertContains(rejected, "stale or unavailable")
                self.assertIsNone(rejected.context["preview_data"])

    def test_unsupported_strategy_cannot_fall_back_to_default(self):
        with patch("core.views.cloning.preview_cloning_construct") as preview:
            for step in ("assets", "preview", "save"):
                response = self.client.post(self.url, self.data | {"step": step, "assembly_strategy": "golden_gate"})
                self.assertContains(response, "Unsupported assembly strategy")
                self.assertNotContains(response, "data-cloning-save-form")
            preview.assert_not_called()
        self.assertFalse(CloningConstruct.objects.exists())

    def test_ambiguous_unavailable_and_oversized_sources_are_rejected(self):
        duplicate = self.upload("dup", "AAA\n>dup\nCCC")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            cloning.resolve_asset_choice(user=self.user, choice=f"sequence_file:{duplicate.pk}:dup")
        with self.assertRaisesRegex(ValueError, "not available"):
            cloning.resolve_asset_choice(user=self.user, choice="template:private.gb:dup")
        with patch.object(cloning, "MAX_PREVIEW_BASES", 4):
            rejected = self.client.post(self.url, self.data | {"step": "preview"})
            self.assertContains(rejected, "Preview is limited")
            self.assertIsNone(rejected.context["preview_data"])

    def test_excess_overlays_do_not_reach_map_or_save(self):
        data = self.data | {"step": "save", "selected_enzymes": ["EcoRI"] * (cloning.MAX_MAP_OVERLAYS + 1)}
        response = self.client.post(self.url, data)
        self.assertContains(response, "Show at most")
        self.assertIsNone(response.context["map_payload"])
        self.assertFalse(CloningConstruct.objects.exists())

    def test_large_overlay_retains_count_without_rendering_truncated_data(self):
        data = self.data | {"step": "preview", "selected_enzymes": ["EcoRI"]}
        with patch.object(cloning, "MAX_MAP_MARKERS", 0):
            response = self.client.post(self.url, data)
        payload = response.context["map_payload"]
        row = next(item for item in payload["enzymes"] if item["name"] == "EcoRI")
        self.assertGreater(row["vectorCount"], payload["markerLimit"])
        self.assertEqual(row["vectorCutPositions"], [])
        self.assertFalse(response.context["visual_preview"].vector_map.restriction_sites)

    def test_preview_authorizes_selected_sources_without_loading_inventory(self):
        with patch("core.forms._build_cloning_asset_choices", return_value=[]) as inventory:
            response = self.client.post(self.url, self.data | {"step": "preview"})
            self.assertIsNotNone(response.context["preview_data"])
            self.insert.uploaded_by = User.objects.create_user(username="private_owner")
            self.insert.save()
            self.insert.users.remove(self.user)
            denied = self.client.post(self.url, self.data | {"step": "preview"})
            self.assertContains(denied, "Selected sequence file is not available")
            self.assertIsNone(denied.context["map_payload"])
            inventory.assert_not_called()

    def test_search_failure_is_not_an_empty_result(self):
        with patch.object(cloning.CommOnly, "search", return_value={}):
            empty = self.client.post(self.url, self.data | {"step": "assets"})
        self.assertContains(empty, "No restriction enzymes were detected")
        for step in ("assets", "preview", "save"):
            with self.subTest(step=step), patch.object(
                cloning.CommOnly, "search", side_effect=RuntimeError("private backend detail"),
            ):
                failed = self.client.post(self.url, self.data | {"step": step})
                self.assertContains(failed, 'data-error-code="search_unavailable"', status_code=503)
                self.assertNotContains(failed, "private backend detail", status_code=503)
                self.assertNotContains(failed, "data-cloning-save-form", status_code=503)
        self.assertFalse(CloningConstruct.objects.exists())

    def test_search_results_are_shared_only_within_one_request(self):
        with patch.object(cloning.CommOnly, "search", wraps=cloning.CommOnly.search) as search:
            for expected in (2, 4):
                response = self.client.post(self.url, self.data | {"step": "preview"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(search.call_count, expected)

    def test_second_source_failure_discards_partial_state_and_allows_retry(self):
        with patch.object(cloning.CommOnly, "search", side_effect=[{}, RuntimeError("unavailable")]):
            response = self.client.post(self.url, self.data | {"step": "assets"})
        self.assertEqual(response.status_code, 503)
        self.assertNotContains(response, "cloning-map-data", status_code=503)
        retried = self.client.post(self.url, self.data | {"step": "assets"})
        self.assertContains(retried, "cloning-map-data")

    def test_historical_read_and_export_do_not_upgrade_validation(self):
        saved = CloningConstruct.objects.create(
            name="Old record", creator=self.user, is_valid=True,
            vector_source_type="sequence_file", vector_sequence_file=self.vector, vector_record_id="vec",
            insert_source_type="sequence_file", insert_sequence_file=self.insert, insert_record_id="ins",
            assembly_strategy=CloningConstruct.STRATEGY_RESTRICTION_LIGATION,
            left_enzyme="EcoRI", right_enzyme="BamHI", assembled_sequence="GATGCATGCGATCC",
            validation_messages=["Construct assembled successfully using two-enzyme cloning. "
                                 "Insert has no generated restriction ends for compatibility checking; "
                                 "legacy full-insert mode was used."],
        )
        saved.users.add(self.user)
        for url in (reverse("cloning_construct_detail", args=[saved.pk]), reverse("cloning_construct_list")):
            response = self.client.get(url)
            self.assertContains(response, "Legacy unverified")
            self.assertNotContains(response, "assembled successfully")
        record = cloning_exports.build_cloning_construct_record(saved)
        self.assertEqual(str(record.seq), "GATGCATGCGATCC")
        self.assertIn("unverified", record.annotations["comment"])
        saved.refresh_from_db()
        self.assertTrue(saved.is_valid)
        self.assertEqual(saved.assembled_sequence, "GATGCATGCGATCC")
        saved.detail_display_snapshot = {"validation_version": 1}
        with self.assertRaisesRegex(ValueError, "could not be reproduced"):
            cloning_exports.build_cloning_construct_record(saved)
        saved.refresh_from_db()
        saved.assembled_sequence = "AAAA"
        with self.assertRaisesRegex(ValueError, "could not be reproduced"):
            cloning_exports.build_cloning_construct_record(saved)


class ArchiveFixtureMixin:
    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=media.name))
        self.media = Path(media.name)
        self.user = User.objects.create_user(username="archive_owner")
        self.client.force_login(self.user)
        record = SeqRecord(Seq("AAAA"), id="example", description="")
        record.annotations = {"molecule_type": "DNA", "topology": "linear"}
        output = StringIO()
        SeqIO.write(record, output, "genbank")
        self.content = output.getvalue()
        self.snapshot = {
            "validation_version": 1,
            "genbank": self.content,
            "review": {
                "version": 1,
                "plan": {"strategy": "restriction_ligation", "left": "A", "right": "B"},
                "sources": [
                    {"role": role, "choice": f"template:{role}.gb", "record": role,
                     "fragment": None, "name": role, "sha256": "0" * 64, "circular": False}
                    for role in ("vector", "insert")
                ],
                "result": {
                    "length": 4, "circular": False,
                    "sha256": sha256(b"AAAA").hexdigest(),
                    "export_sha256": sha256(self.content.encode()).hexdigest(),
                },
            },
        }
        self.saved = CloningConstruct.objects.create(
            name="Example", creator=self.user, is_valid=True, assembled_sequence="AAAA",
            vector_source_type="template", vector_template_name="vector.gb", vector_record_id="vector",
            insert_source_type="template", insert_template_name="insert.gb", insert_record_id="insert",
            assembly_strategy="restriction_ligation", left_enzyme="A", right_enzyme="B",
            detail_display_snapshot=self.snapshot, archive_version=1,
        )
        self.saved.users.add(self.user)
        self.detail = reverse("cloning_construct_detail", args=[self.saved.pk])
        self.download = reverse("cloning_construct_download_genbank", args=[self.saved.pk])
        self.save = reverse("cloning_construct_save_sequence_file", args=[self.saved.pk])


class ArchiveIntegrityTests(ArchiveFixtureMixin, TestCase):
    def test_history_and_comparison_use_archived_features_only(self):
        other = CloningConstruct.objects.get(pk=self.saved.pk)
        other.pk = None
        record = SeqIO.read(StringIO(self.content), "genbank")
        record.features.append(SeqFeature(FeatureLocation(0, 3, strand=-1), type="misc_feature",
                                          qualifiers={"label": ["Original note"]}))
        output = StringIO()
        SeqIO.write(record, output, "genbank")
        other.detail_display_snapshot["genbank"] = output.getvalue()
        other.detail_display_snapshot["review"]["result"]["export_sha256"] = sha256(
            output.getvalue().encode()
        ).hexdigest()
        other.save()
        other.users.add(self.user)
        url = reverse("compare_constructs", args=[self.saved.pk, other.pk])
        page = self.client.get(url)
        self.assertContains(page, "Right only")
        self.assertContains(page, "Original note")
        history = reverse("workspace_history")
        self.assertContains(self.client.get(history), "Verified archive", count=2)
        other.detail_display_snapshot = {}
        other.save()
        self.assertContains(self.client.get(history), "Archive unavailable")
        self.assertNotContains(self.client.get(url), "Original note", status_code=409)
        other.users.clear()
        self.assertNotContains(self.client.get(history), "Archive unavailable")

    def test_comparison_rechecks_both_permissions_and_integrity(self):
        choose = reverse("choose_comparison", args=[self.saved.pk])
        self.assertContains(self.client.get(self.detail), choose)
        other = CloningConstruct.objects.get(pk=self.saved.pk)
        other.pk = None
        other.creator = User.objects.create_user(username="other_author")
        other.name = "Private copy"
        other.save()
        compare = reverse("compare_constructs", args=[self.saved.pk, other.pk])
        swap = reverse("compare_constructs", args=[other.pk, self.saved.pk])
        self.assertNotContains(self.client.get(choose), other.name)
        self.assertEqual(self.client.get(compare).status_code, 404)
        self.assertEqual(self.client.get(swap).status_code, 404)
        other.users.add(self.user)
        self.assertContains(self.client.get(choose), compare)
        self.assertNotContains(self.client.get(choose, {"q": "absent"}), compare)
        page = self.client.get(compare)
        self.assertEqual(page.context["changes"], [("Name", self.saved.name, other.name)])
        self.assertContains(page, swap)
        self.assertNotContains(page, self.content)
        self.assertEqual(self.client.post(compare).status_code, 405)
        other.name = self.saved.name
        other.save()
        self.assertContains(self.client.get(compare), "The compared fields match")
        other.detail_display_snapshot = {}
        other.save()
        for url in (compare, swap):
            self.assertContains(self.client.get(url), "Archive unavailable", status_code=409)
        other.users.remove(self.user)
        self.assertEqual(self.client.get(compare).status_code, 404)

    def test_comparison_will_not_reconstruct_legacy_records(self):
        old = CloningConstruct.objects.create(name="Historical", creator=self.user)
        old.users.add(self.user)
        url = reverse("compare_constructs", args=[self.saved.pk, old.pk])
        with patch("core.services.cloning_exports._resolve_construct_asset") as resolve:
            self.assertContains(self.client.get(url), "two archived records", status_code=409)
            resolve.assert_not_called()

    def test_archive_check_counts_without_writes_or_record_content(self):
        legacy = CloningConstruct.objects.create(name="Historical row", creator=self.user)
        broken = CloningConstruct.objects.create(
            name="Confidential row", creator=self.user, archive_version=2,
            detail_display_snapshot={},
        )
        output = StringIO()
        with self.assertNumQueries(1), self.assertRaisesRegex(CommandError, "integrity check failed"):
            call_command("check_archives", stdout=output)
        self.assertIn("Verified 1 · Historical without archive 1 · Damaged 1", output.getvalue())
        self.assertNotIn(broken.name, output.getvalue())
        self.assertNotIn("#", output.getvalue())
        self.assertNotIn(self.content, output.getvalue())
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("check_archives", "--show-ids", stdout=output)
        self.assertIn(f"construct #{broken.pk}", output.getvalue())
        for row in (legacy, self.saved):
            call_command("check_archives", "--id", str(row.pk), stdout=StringIO())
        with self.assertRaisesRegex(CommandError, "No matching"):
            call_command("check_archives", "--id", "0", stdout=StringIO())
        broken.refresh_from_db()
        self.assertEqual(broken.detail_display_snapshot, {})

    def test_saved_status_distinguishes_archives_and_historical_exports(self):
        listing = reverse("cloning_construct_list")
        linear = reverse("cloning_construct_linear_view", args=[self.saved.pk])
        for url in (listing, self.detail):
            page = self.client.get(url)
            self.assertContains(page, "Archived")
            self.assertNotContains(page, "This record has no archived export")

        self.saved.archive_version = None
        self.saved.detail_display_snapshot = {"validation_version": 1}
        self.saved.save()
        for url in (listing, self.detail):
            page = self.client.get(url)
            self.assertContains(page, "Historical")
            self.assertNotContains(page, "Legacy unverified")
        record = SeqIO.read(StringIO(self.content), "genbank")
        with patch("core.views.cloning.build_cloning_construct_record", return_value=record):
            for url in (self.detail, linear):
                self.assertContains(self.client.get(url), "This record has no archived export")
        self.saved.refresh_from_db()
        self.assertTrue(self.saved.is_valid)
        self.assertIsNone(self.saved.archive_version)

    def test_existing_archive_remains_readable_without_original_media(self):
        self.assertContains(self.client.get(self.detail), "Source revisions")
        with patch.object(SeqIO, "read", wraps=SeqIO.read) as parse:
            linear = self.client.get(reverse("cloning_construct_linear_view", args=[self.saved.pk]))
            self.assertEqual(linear.status_code, 200)
            self.assertEqual(parse.call_count, 1)
        self.assertEqual(self.client.get(self.download).content.decode(), self.content)
        response = self.client.post(self.save, {"name": "Export", "file_type": "genbank"})
        self.assertEqual(response.status_code, 302)
        saved = SequenceFile.objects.get()
        self.assertEqual(Path(saved.file.path).read_bytes(), self.content.encode())
        self.assertTrue(saved.users.filter(pk=self.user.pk).exists())

    def test_archive_access_follows_construct_sharing_after_source_revocation(self):
        reader = User.objects.create_user(username="archive_reader")
        source = SequenceFile.objects.create(
            name="Source", uploaded_by=self.user, file_type="genbank",
            file=SimpleUploadedFile("source.gb", self.content.encode()),
        )
        source.users.add(reader)
        self.saved.vector_source_type = "sequence_file"
        self.saved.vector_sequence_file = source
        self.saved.vector_template_name = ""
        self.snapshot["review"]["sources"][0]["choice"] = f"sequence_file:{source.pk}"
        self.snapshot["review"]["sources"][0]["name"] = "Original label"
        self.saved.save()
        self.saved.users.add(reader)
        self.client.force_login(reader)
        source.users.remove(reader)
        source.name = "Private rename"
        source.save()

        listing = reverse("cloning_construct_list")
        for url in (listing, self.detail):
            page = self.client.get(url)
            self.assertNotContains(page, source.name)
            self.assertContains(page, "Original label")
        self.assertNotContains(self.client.get(listing, {"q": source.name}), self.detail)
        self.assertContains(self.client.get(listing, {"q": "Original label"}), self.detail)

        linear = reverse("cloning_construct_linear_view", args=[self.saved.pk])
        payload = {"name": "Export", "file_type": "genbank"}
        self.assertContains(self.client.get(self.detail), "Source revisions")
        self.assertEqual(self.client.get(linear).status_code, 200)
        self.assertEqual(self.client.get(self.download).content.decode(), self.content)
        self.assertEqual(self.client.post(self.save, payload).status_code, 302)

        self.saved.users.remove(reader)
        source.users.add(reader)
        for url in (self.detail, linear, self.download):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(self.save, payload).status_code, 404)
        self.assertEqual(SequenceFile.objects.filter(uploaded_by=reader).count(), 1)

    def test_legacy_reads_require_each_file_product_and_parent(self):
        reader = User.objects.create_user(username="legacy_reader")
        direct, parent = [
            SequenceFile.objects.create(name=name, uploaded_by=self.user, file_type="genbank",
                                        file=SimpleUploadedFile(f"{name}.gb", self.content.encode()))
            for name in ("Direct", "Parent")
        ]
        product = PCRProduct.objects.create(
            name="Private product", creator=self.user, sequence_file=parent, record_id="example",
            start=1, end=4, sequence="AAAA",
        )
        CloningConstruct.objects.filter(pk=self.saved.pk).update(
            archive_version=None, detail_display_snapshot={"validation_version": 1},
            vector_source_type="sequence_file", vector_sequence_file=direct, vector_template_name="",
            insert_source_type="pcr_product", insert_pcr_product=product, insert_template_name="",
            is_valid=False, creator=reader,
        )
        self.saved.users.add(reader)
        self.client.force_login(reader)
        listing = reverse("cloning_construct_list")
        linear = reverse("cloning_construct_linear_view", args=[self.saved.pk])
        review = reverse("cloning_construct_create") + f"?review_construct={self.saved.pk}"
        delete = reverse("cloning_construct_delete", args=[self.saved.pk])
        for source in (direct, product, parent):
            source.users.add(reader)
        for source in (direct, product, parent):
            with self.subTest(source=source.name):
                source.users.remove(reader)
                page = self.client.get(listing)
                self.assertContains(page, "Source access required")
                self.assertContains(page, delete)
                for url in (self.detail, linear, self.download, review):
                    self.assertNotContains(page, f'href="{url}"')
                    self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(self.save, {"name": "Copy", "file_type": "genbank"}).status_code, 404)
                for name in (direct.name, product.name):
                    self.assertNotContains(page, name)
                    self.assertNotContains(self.client.get(listing, {"q": name}), delete)
                source.users.add(reader)
        self.assertContains(self.client.get(self.detail), product.name)
        self.assertContains(self.client.get(listing, {"q": product.name}), self.detail)
        parent.users.remove(reader)
        self.assertEqual(self.client.post(delete).status_code, 302)

    def test_list_renders_archive_and_legacy_status_without_loading_large_fields(self):
        legacy = CloningConstruct.objects.create(
            name="Legacy", creator=self.user, is_valid=True, assembled_sequence="AAAA",
            left_enzyme="A", right_enzyme="B", assembly_strategy="restriction_ligation",
        )
        legacy.users.add(self.user)
        response = self.client.get(reverse("cloning_construct_list"))
        self.assertContains(response, "Legacy unverified")
        self.assertContains(response, "Archived")
        rows = list(response.context["constructs"])
        self.assertEqual(len(rows), 2)
        with self.assertNumQueries(0):
            self.assertEqual(sum(row.is_unverified_legacy for row in rows), 1)
            for row in rows:
                self.assertTrue(row.vector_asset_label)
                self.assertTrue(row.insert_asset_label)
                self.assertIn("assembled_sequence", row.get_deferred_fields())
                self.assertIn("detail_display_snapshot", row.get_deferred_fields())

    def test_invalid_archive_payload_is_rejected_even_with_matching_checksum(self):
        self.snapshot["genbank"] = "not a record"
        self.snapshot["review"]["result"]["export_sha256"] = sha256(b"not a record").hexdigest()
        self.saved.save()
        self.assertContains(self.client.get(self.detail), "Archive unavailable")
        self.assertEqual(self.client.get(self.download).status_code, 400)

    def test_invalid_display_blocks_comparison_and_maintenance_check_even_with_valid_checksum(self):
        self.snapshot["review"]["version"] = self.saved.archive_version = 2
        self.snapshot["junction_contexts"] = [None]
        self.snapshot["snapshot_sha256"] = snapshot_checksum(self.snapshot)
        self.saved.save()
        choose = reverse("choose_comparison", args=[self.saved.pk])
        self.assertContains(self.client.get(choose), "Archive unavailable", status_code=409)
        with self.assertRaisesRegex(CommandError, "integrity check failed"):
            call_command("check_archives", stdout=StringIO())
        self.assertEqual(self.client.get(self.download).status_code, 400)

    def test_archive_rejects_malformed_source_metadata_without_loading_originals(self):
        source = self.snapshot["review"]["sources"][1]
        for field, invalid in (("name", None), ("sha256", "z" * 64), ("circular", "false")):
            with self.subTest(field=field):
                original = source[field]
                source[field] = invalid
                self.saved.save()
                self.assertContains(self.client.get(self.detail), "Archive unavailable")
                self.assertEqual(self.client.get(self.download).status_code, 400)
                source[field] = original

    def test_inconsistent_metadata_blocks_all_read_paths(self):
        for change in (
            {"left_enzyme": "changed"}, {"vector_record_id": "changed"},
            {"insert_fragment_index": 1}, {"assembled_length": 100},
            {"archive_version": 2}, {"archive_version": 0},
            {"detail_display_snapshot": {}}, {"detail_display_snapshot": {"validation_version": 1}},
            {"detail_display_snapshot": dict(self.snapshot, junction_contexts=[None])},
            {"detail_display_snapshot": dict(self.snapshot, cut_site_previews=[
                {"enzyme_name": "A", "site_sequence": "", "vector_cut_positions": "12"},
            ])},
            {"detail_display_snapshot": dict(self.snapshot, source_errors="unexpected")},
            {"detail_display_snapshot": dict(self.snapshot, junction_context_window=True)},
            {"detail_display_snapshot": dict(self.snapshot, review=dict(
                self.snapshot["review"], result=dict(self.snapshot["review"]["result"], circular=0)
            ))},
        ):
            with self.subTest(change=change):
                CloningConstruct.objects.filter(pk=self.saved.pk).update(**change)
                self.assertEqual(self.client.get(self.download).status_code, 400)
                detail = self.client.get(self.detail)
                self.assertContains(detail, "Archive unavailable")
                self.assertNotContains(detail, "Save to Sequence File")
                self.assertNotContains(detail, "Full Assembled Sequence")
                self.assertNotContains(detail, "Download GenBank")
                linear = reverse("cloning_construct_linear_view", args=[self.saved.pk])
                self.assertRedirects(self.client.get(linear), self.detail)
                response = self.client.post(self.save, {"name": "Export", "file_type": "genbank"})
                self.assertEqual(response.status_code, 400)
                self.assertFalse(SequenceFile.objects.exists())
                self.saved.save()

    def test_missing_archive_is_visible_in_the_list_without_loading_snapshot(self):
        for version in (1, 2):
            with self.subTest(version=version):
                CloningConstruct.objects.filter(pk=self.saved.pk).update(
                    archive_version=version, detail_display_snapshot={},
                )
                page = self.client.get(reverse("cloning_construct_list"))
                self.assertContains(page, "Archive unavailable")
                self.assertNotContains(page, "Legacy unverified")
                self.assertNotContains(page, self.download)
                row = list(page.context["constructs"])[0]
                self.assertIn("detail_display_snapshot", row.get_deferred_fields())
                with patch("core.services.cloning_exports._resolve_construct_asset") as resolve:
                    self.assertEqual(self.client.get(self.download).status_code, 400)
                    resolve.assert_not_called()

    def test_incomplete_archive_never_falls_back_to_live_data(self):
        for missing in ("review", "genbank"):
            with self.subTest(missing=missing), patch("core.services.cloning_exports._resolve_construct_asset") as resolve:
                self.saved.detail_display_snapshot = {k: v for k, v in self.snapshot.items() if k != missing}
                self.saved.save()
                self.assertContains(self.client.get(self.detail), "Archive unavailable")
                self.assertEqual(self.client.get(self.download).status_code, 400)
                resolve.assert_not_called()

    def test_export_access_failure_rolls_back_file_and_database_row(self):
        original = self.media / "sequence_files" / "Export.gb"
        original.parent.mkdir()
        original.write_bytes(b"existing")
        manager = SequenceFile.users.related_manager_cls
        with patch.object(manager, "add", side_effect=RuntimeError("access write failed")):
            with self.assertRaisesRegex(RuntimeError, "access write failed"):
                cloning_exports.save_cloning_construct_sequence_file(
                    construct=self.saved, user=self.user, name="Export",
                )
        self.assertFalse(SequenceFile.objects.exists())
        self.assertEqual([path for path in self.media.rglob("*") if path.is_file()], [original])
        self.assertEqual(original.read_bytes(), b"existing")
