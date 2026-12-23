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
