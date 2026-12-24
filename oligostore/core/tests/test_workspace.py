import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import CompoundLocation, FeatureLocation, SeqFeature
from Bio.SeqRecord import SeqRecord
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from core.tests.workspace_map_fixture import circular_example

from core.models import (
    CloningConstruct, PCRProduct, Primer, PrimerBindingResult, PrimerPair, Project,
    SequenceFeature, SequenceFile, WorkspaceEvent,
)


class WorkspaceTests(TestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.owner = User.objects.create_user(username="owner")
        self.reader = User.objects.create_user(username="reader")
        self.client.force_login(self.owner)
        self.source = SequenceFile.objects.create(
            name="Sample", uploaded_by=self.owner, file_type="fasta",
            file=SimpleUploadedFile("test.fa", b">one\nAAAA\n>two\nCCCCCC\n"),
        )
        self.view = reverse("workspace_file", args=[self.source.pk])
        self.save = reverse("workspace_annotation", args=[self.source.pk])
        self.path = Path(self.source.file.path)
        self.data = self.client.get(self.view, {"record": 2}).context["data"]
        self.payload = dict(action="create", record=2, record_id="two", revision=self.data["revision"],
                            start=2, end=5, strand=-1, label="Lab note", category="Region", color="#8923ab")

    def test_record_navigation_and_revocation(self):
        self.assertEqual(self.data["initial"], "CCCCCC")
        self.assertFalse(self.data["circular"])
        self.assertContains(self.client.get(reverse("home")), self.view + "?record=2")
        self.assertEqual(self.client.get(self.view, {"record": 3}).status_code, 400)
        self.source.users.add(self.reader)
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(self.view), 'id="annotation-form"')
        self.assertEqual(self.client.post(self.save, self.payload).status_code, 404)
        self.source.users.remove(self.reader)
        self.assertEqual(self.client.get(self.view).status_code, 404)
        self.assertNotContains(self.client.get(reverse("home")), "Sample")
        self.assertEqual(self.client.get(self.data["region"]).status_code, 404)

    def test_annotation_lifecycle_and_events(self):
        original = self.path.read_bytes()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.save, self.payload).status_code, 403)
        self.assertEqual(self.client.get(self.save).status_code, 405)
        self.assertEqual(self.client.post(self.save, self.payload).status_code, 200)
        feature = SequenceFeature.objects.get()
        self.assertEqual((feature.strand, feature.start, feature.end), (-1, 2, 5))
        self.assertContains(self.client.get(self.view, {"record": 2}), "Lab note")
        self.assertNotContains(self.client.get(self.view), "Lab note")
        edit = dict(self.payload, feature=feature.pk, action="edit", version=1, label="Updated")
        self.assertEqual(self.client.post(self.save, edit).status_code, 200)
        self.assertEqual(self.client.post(self.save, edit).status_code, 409)
        delete = dict(edit, version=2, action="delete")
        self.assertEqual(self.client.post(self.save, delete).status_code, 400)
        self.assertEqual(self.client.post(self.save, dict(delete, confirm="yes")).status_code, 200)
        self.assertFalse(SequenceFeature.objects.exists())
        self.assertEqual(WorkspaceEvent.objects.count(), 3)
        self.assertEqual(WorkspaceEvent.objects.first().changes["before"]["label"], "Updated")
        self.assertEqual(self.path.read_bytes(), original)

    def test_reject_invalid_ambiguous_and_stale_edits(self):
        for change in ({"start": 0}, {"end": 7}, {"start": 6}, {"strand": 0}, {"color": "red"}):
            self.assertEqual(self.client.post(self.save, dict(self.payload, **change)).status_code, 400)
        self.path.write_bytes(b">one\nAAAA\n>two\nTTTTTT\n")
        self.assertEqual(self.client.post(self.save, self.payload).status_code, 409)
        self.path.write_bytes(b">two\nAAAA\n>two\nTTTTTT\n")
        page = self.client.get(self.view, {"record": 2})
        self.assertContains(page, "Duplicate or unavailable identifier")
        self.assertEqual(self.client.post(self.save, dict(
            self.payload, revision=page.context["data"]["revision"]
        )).status_code, 409)
        self.assertFalse(WorkspaceEvent.objects.exists())

    def test_circular_map_payload_respects_source_and_permissions(self):
        source = circular_example(self.owner)
        url = reverse("workspace_file", args=[source.pk])
        response = self.client.get(url)
        data = response.context["data"]
        self.assertTrue(data["circular"])
        self.assertEqual((data["number"], data["length"], data["total"]), (1, 6400, 16))
        boundary = data["features"][0]
        self.assertEqual((boundary["start"], boundary["end"]), (6091, 286))
        self.assertEqual(boundary["parts"], [[6091, 6400, 1], [1, 286, 1]])
        self.assertEqual(data["features"][5]["strand"], -1)
        self.assertEqual(len(data["initial"]), 4096)
        query = {"record": 1, "start": 6380, "end": 6400, "revision": data["revision"]}
        self.assertEqual(self.client.get(data["region"], query).json()["sequence"], "N" * 21)
        self.assertEqual(self.client.get(data["region"], dict(query, revision="stale")).status_code, 409)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(data["region"], query).status_code, 404)

    def test_circular_import_and_overlapping_local_features(self):
        record = SeqRecord(Seq("C" * 24), id="sample", description="test")
        record.annotations = {"molecule_type": "DNA", "topology": "circular"}
        record.features = [SeqFeature(CompoundLocation([
            FeatureLocation(0, 3, strand=-1), FeatureLocation(20, 24, strand=-1),
        ]), type="gene", qualifiers={"label": ["Across origin"]})]
        output = StringIO()
        SeqIO.write(record, output, "genbank")
        self.path.write_text(output.getvalue())
        self.source.file_type = "genbank"
        self.source.save()
        data = self.client.get(self.view).context["data"]
        self.assertTrue(data["circular"])
        self.assertEqual(data["features"][0]["parts"], [[1, 3, -1], [21, 24, -1]])
        for start in [20, 21]:
            payload = dict(self.payload, start=start, end=2, record=1, record_id="sample", revision=data["revision"])
            self.assertEqual(self.client.post(self.save, payload).status_code, 200)
        self.assertEqual(len(self.client.get(self.view).context["data"]["features"]), 3)

    def test_project_membership_and_revocation(self):
        project = Project.objects.create(name="Collection", creator=self.owner)
        project.users.add(self.owner, self.reader)
        dashboard = reverse("project_dashboard", args=[project.pk])
        add = reverse("project_membership", args=[project.pk, "file", self.source.pk, "add"])
        remove = reverse("project_membership", args=[project.pk, "file", self.source.pk, "remove"])
        self.assertEqual(self.client.get(add).status_code, 405)
        old = reverse("project_add_sequencefile", args=[project.pk, self.source.pk])
        self.assertEqual(self.client.get(old).status_code, 405)
        self.assertContains(self.client.get(dashboard, {"mode": "add"}), add)
        for _ in range(2):
            self.assertRedirects(self.client.post(add), dashboard)
        self.assertEqual(WorkspaceEvent.objects.count(), 1)
        self.assertContains(self.client.get(dashboard, {"kind": "file", "q": "amp"}), remove)
        self.client.force_login(self.reader)
        self.assertNotContains(self.client.get(dashboard), self.source.name)
        self.assertEqual(self.client.post(remove).status_code, 404)
        self.assertEqual(self.client.get(reverse("project_download_sequence_files", args=[project.pk])).status_code, 302)
        self.source.users.add(self.reader)
        self.assertRedirects(self.client.post(remove), dashboard)
        self.assertTrue(SequenceFile.objects.filter(pk=self.source.pk).exists())
        self.assertEqual(WorkspaceEvent.objects.count(), 2)

    def test_global_search_matches_identifiers_and_features_and_rechecks_access(self):
        self.client.post(self.save, self.payload)
        search = reverse("workspace_search")
        self.source.users.add(self.reader)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(search, {"term": "Lab note"}), "feature=f")
        self.assertContains(self.client.get(search, {"term": "two"}), "record=2")
        self.assertContains(self.client.get(reverse("workspace_history")), "identifier=two")
        self.source.users.remove(self.reader)
        self.assertNotContains(self.client.get(search, {"term": "Lab"}), "Lab note")
        self.assertNotContains(self.client.get(search, {"term": "two"}), "record=2")
        self.assertNotContains(self.client.get(reverse("workspace_history")), "identifier=two")

    def test_saved_records_are_scoped_by_grant_file_and_identifier(self):
        url = reverse("workspace_saved_products", args=[self.source.pk])
        params = dict(record=2, revision=self.data["revision"])
        def save(label, identifier="two"):
            return PCRProduct.objects.create(creator=self.owner, name=label, sequence_file=self.source,
                                             record_id=identifier, sequence="NNNN", start=1, end=4)
        shared = save("Visible")
        shared.users.add(self.reader)
        save("Other record", "one").users.add(self.reader)
        save("Private")
        project = Project.objects.create(name="Granted project", creator=self.owner)
        project.users.add(self.reader)
        project.pcr_products.add(shared)
        private = Project.objects.create(name="Private project", creator=self.owner)
        private.pcr_products.add(shared)
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(url, params).status_code, 404)
        self.source.users.add(self.reader)
        response = self.client.get(url, params)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response.json()["count"], 1)
        item = response.json()["rows"][0]
        self.assertEqual(item["label"], "Visible")
        self.assertIsNone(item["interval"])  # Linear record
        self.assertEqual(item["url"], reverse("workspace_record", args=["product", shared.pk]))
        self.assertEqual([p["label"] for p in item["projects"]], ["Granted project"])
        self.assertNotContains(response, "NNNN")
        self.assertNotContains(response, "Private")
        self.assertEqual(self.client.post(url, params).status_code, 405)
        self.assertEqual(self.client.get(url, dict(params, record=1)).status_code, 409)
        project.users.remove(self.reader)
        self.assertFalse(self.client.get(url, params).json()["rows"][0]["projects"])
        shared.users.remove(self.reader)
        self.assertEqual(self.client.get(url, params).json()["count"], 0)
        self.source.users.clear()
        self.assertEqual(self.client.get(url, params).status_code, 404)

    def test_saved_intervals_use_only_stored_positions_within_current_circle(self):
        source = circular_example(self.owner)
        source.users.add(self.reader)
        data = self.client.get(reverse("workspace_file", args=[source.pk])).context["data"]
        params = dict(record=1, revision=data["revision"])
        items = {}
        for label, start, end in [("Wrap", 6400, 1), ("Single", 1, 1), ("Full", 1, 6400),
                                  ("Zero", 0, 1), ("Past", 1, 6401), ("Negative", 1, -2),
                                  ("Private", 1, 100)]:
            item = PCRProduct.objects.create(creator=self.owner, name=label, sequence_file=source,
                                             record_id="Atlas-04", sequence="NNNN", start=start, end=end)
            if label != "Private":
                item.users.add(self.reader)
                items[label] = item
        self.client.force_login(self.reader)
        response = self.client.get(data["products"], params)
        self.assertNotContains(response, "NNNN")
        rows = {row["label"]: row for row in response.json()["rows"]}
        self.assertEqual(rows.keys(), items.keys())
        self.assertEqual(rows["Wrap"]["length"], 4)
        for name, item in items.items():
            self.assertEqual(rows[name]["key"], str(item.pk))
            expected = dict(start=item.start, end=item.end) if name in {"Wrap", "Single", "Full"} else None
            self.assertEqual(rows[name]["interval"], expected)
        items["Wrap"].users.clear()
        self.assertNotContains(self.client.get(data["products"], params), "Wrap")
        self.assertEqual(self.client.get(data["products"], dict(params, revision="old")).status_code, 409)

    def test_saved_record_paging_and_stale_or_ambiguous_source(self):
        url = self.data["products"]
        params = dict(record=2, revision=self.data["revision"], order="name", q="sAMple")
        PCRProduct.objects.bulk_create([
            PCRProduct(creator=self.owner, name=f"Sample {i:02}", sequence_file=self.source,
                       record_id="two", sequence="NN", start=1, end=2) for i in range(24)
        ])
        self.assertEqual(len(self.client.get(url, params).json()["rows"]), 20)
        info = self.client.get(url, dict(params, page=2)).json()
        self.assertEqual([r["label"] for r in info["rows"]], [f"Sample {i}" for i in range(20, 24)])
        self.assertEqual(self.client.get(url, dict(params, q="none")).json()["count"], 0)
        self.path.write_bytes(b">one\nAA\n>two\nNNNNNN\n")
        self.assertEqual(self.client.get(url, params).status_code, 409)
        self.path.write_bytes(b">two\nAA\n>two\nNNNNNN\n")
        duplicate = self.client.get(self.view, {"record": 2}).context["data"]
        self.assertIsNone(duplicate["products"])
        self.assertEqual(self.client.get(url, dict(params, revision=duplicate["revision"])).status_code, 409)
        self.assertEqual(self.client.get(url, dict(params, record=99)).status_code, 400)

    def test_provenance_graph_checks_both_ends(self):
        product = PCRProduct.objects.create(creator=self.owner, name="Child", sequence_file=self.source,
                                            record_id="one", sequence="AAAA", start=1, end=4)
        product.users.add(self.reader)
        self.client.force_login(self.reader)
        url = reverse("workspace_record", args=["product", product.pk])
        target = reverse("workspace_record", args=["file", self.source.pk])
        self.assertNotContains(self.client.get(url), target)
        self.assertNotContains(self.client.get(reverse("pcrproduct_detail", args=[product.pk])), self.source.name)
        filtered = self.client.get(reverse("pcrproduct_list"), {"q": self.source.name})
        self.assertEqual(filtered.context["page_obj"].paginator.count, 0)
        self.assertEqual(self.client.get(target).status_code, 404)
        self.source.users.add(self.reader)
        self.assertContains(self.client.get(url), target)
        self.assertContains(self.client.get(target), url)
        product.users.remove(self.reader)
        self.assertNotContains(self.client.get(target), url)

    def test_direct_and_indirect_project_links(self):
        project = Project.objects.create(name="Collection", creator=self.owner)
        project.users.add(self.owner)
        primers = [Primer.objects.create(creator=self.owner, primer_name=name, sequence="AAAA")
                   for name in ("Visible primer", "Hidden primer")]
        primers[0].users.add(self.owner)
        pair = PrimerPair.objects.create(name="Shared pair", creator=self.owner,
                                         forward_primer=primers[0], reverse_primer=primers[1])
        pair.users.add(self.owner)
        project.primerpairs.add(pair)
        dashboard = reverse("project_dashboard", args=[project.pk])
        page = self.client.get(dashboard)
        self.assertContains(page, "Via pair")
        self.assertNotContains(page, "Hidden primer")
        construct = CloningConstruct.objects.create(name="Old", creator=self.owner)
        construct.users.add(self.owner)
        for kind, obj in (("primer", primers[0]), ("construct", construct)):
            add = reverse("project_membership", args=[project.pk, kind, obj.pk, "add"])
            self.assertRedirects(self.client.post(add), dashboard)
        project.primerpairs.clear()
        page = self.client.get(dashboard, {"order": "latest"})
        self.assertContains(page, "Visible primer")
        self.assertContains(page, "Review history")
        self.assertNotContains(page, "Via pair")

    def test_stale_feature_cannot_be_reassigned_to_replacement_file(self):
        self.client.post(self.save, self.payload)
        feature = SequenceFeature.objects.get()
        self.path.write_bytes(b">one\nAAAA\n>two\nGGGGGG\n")
        page = self.client.get(self.view, {"record": 2})
        self.assertEqual(page.context["data"]["features"], [])
        current = page.context["data"]["revision"]
        forged = dict(self.payload, feature=feature.pk, revision=current, action="edit", version=1)
        self.assertEqual(self.client.post(self.save, forged).status_code, 409)
        self.assertNotContains(self.client.get(reverse("workspace_search"), {"term": "Lab"}), "Lab note")
        self.assertEqual(WorkspaceEvent.objects.count(), 1)

    def test_primer_link_is_read_only_and_authored_annotations_are_separate(self):
        primer = Primer.objects.create(creator=self.reader, primer_name="Restricted", sequence="AAAA")
        feature = SequenceFeature.objects.create(created_by=self.owner, sequence_file=self.source,
                                                record_id="two", primer=primer, start=2, end=4, label="Binding")
        row = self.client.get(self.view, {"record": 2}).context["data"]["features"][0]
        self.assertFalse(row["editable"])
        self.assertNotIn("url", row)
        forged = dict(self.payload, feature=feature.pk, action="delete", confirm="yes", version=1)
        self.assertEqual(self.client.post(self.save, forged).status_code, 404)
        feature.refresh_from_db()
        self.assertEqual(feature.primer_id, primer.pk)

    def test_saved_analysis_date_requires_a_current_primer_grant(self):
        primer = Primer.objects.create(creator=self.reader, primer_name="Stored reference", sequence="NN")
        result = PrimerBindingResult.objects.create(sequence_file=self.source, record_id="two", primer=primer,
                                                    start=1, end=2, strand="+", mismatches=0)
        primer.users.add(self.owner)
        response = self.client.get(self.view, {"record": 2, "tab": "primers"})
        self.assertIn("no-store", response["Cache-Control"])
        row = response.context["data"]["features"][0]
        self.assertEqual(row["recorded"], result.created_at.date().isoformat())
        self.assertEqual(row["url"], reverse("workspace_record", args=["primer", primer.pk]))
        self.assertFalse(self.client.get(self.view, {"record": 1}).context["data"]["features"])
        primer.users.clear()
        self.assertFalse(self.client.get(self.view, {"record": 2}).context["data"]["features"])

    def test_report_rows_require_current_access_record_number_and_revision(self):
        params = dict(start=1, end=2, sites="1", record=2, revision=self.data["revision"])
        self.source.users.add(self.reader)
        self.client.force_login(self.reader)
        url = self.data["region"]
        rows = [dict(enzyme="Synthetic label", start=1, end=2)]
        with patch("core.views.workspace_files.extract_restriction_sites_in_range", return_value=rows) as report:
            response = self.client.get(url, params)
            self.assertEqual(response.json(), {"sites": rows})
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(self.client.get(url, dict(params, record=1)).status_code, 409)
            self.assertEqual(self.client.get(url, dict(params, revision="stale")).status_code, 409)
            self.path.write_bytes(b">one\nAA\n>two\nNNNNNN\n")
            self.assertEqual(self.client.get(url, params).status_code, 409)
            self.source.users.clear()
            self.assertEqual(self.client.get(url, params).status_code, 404)
            self.assertEqual(report.call_count, 1)

    def test_large_sequence_is_windowed(self):
        self.path.write_bytes(b">large\n" + b"A" * 100000)
        data = self.client.get(self.view).context["data"]
        self.assertEqual(len(data["initial"]), 4096)
        query = dict(start=8000, end=8010, record=1, revision=data["revision"])
        self.assertEqual(self.client.get(data["region"], query).json()["sequence"], "A" * 11)
        self.assertEqual(self.client.get(data["region"], dict(query, end=20000)).status_code, 400)
        self.assertEqual(self.client.get(data["region"], dict(query, revision="stale")).status_code, 409)
