import tempfile
from unittest.mock import patch
from dataclasses import replace

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import CloningConstruct, SequenceFile
from core.services import cloning, cloning_exports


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
