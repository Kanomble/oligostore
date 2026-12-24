"""Chromium and WebKit regressions on Django's test-only live server."""
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.webkitgtk.service import Service as WebKitService
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from core.models import CloningConstruct, Project, SequenceFeature, SequenceFile
from core.services.search_session import SearchUnavailable


class WorkspaceBrowserMixin:
    host = "127.0.0.1"

    def setUp(self):
        super().setUp()
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        self.viewer = User.objects.create_user(username="viewer")
        owner = User.objects.create_user(username="owner")
        self.own = self.upload("own", self.viewer)
        self.shared = self.upload("shared", owner)
        self.shared.users.add(self.viewer)
        self.wait = WebDriverWait(self.browser, 8)
        self.browser.get(self.live_server_url + reverse("login"))
        self.browser.delete_all_cookies()
        self.client.force_login(self.viewer)
        key = settings.SESSION_COOKIE_NAME
        self.browser.add_cookie({"name": key, "value": self.client.cookies[key].value, "path": "/"})

    def upload(self, name, owner):
        return SequenceFile.objects.create(
            name=name, uploaded_by=owner, file_type="fasta",
            file=SimpleUploadedFile(name + ".fa", f">{name}\nAA\n".encode()),
        )

    def visit(self, name, *args):
        self.browser.get(self.live_server_url + reverse(name, args=args))

    def element(self, selector):
        return self.browser.find_element(By.CSS_SELECTOR, selector)

    def submit(self, selector, expected):
        # A POST can reload the same URL. Each destination has a landmark
        # absent from the submitting page, including both error states.
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, expected))
        self.element(selector).click()
        self.wait.until(lambda driver: driver.execute_script(
            "return document.readyState === 'complete' && !!document.querySelector(arguments[0])",
            expected,
        ))

    def assert_status(self, expected):
        status = self.browser.execute_script("return performance.getEntriesByType('navigation')[0].responseStatus")
        self.assertEqual(status, expected)

    def test_workspace_selection_edit_and_history(self):
        feature = SequenceFeature.objects.create(
            sequence_file=self.own, record_id=self.own.name, start=1, end=1, strand=-1,
            label="Local marker", created_by=self.viewer, feature_type="custom",
        )
        self.visit("workspace_file", self.own.pk)
        self.element("[data-tab=map]").click()
        self.element(f'[data-feature="f{feature.pk}"]').send_keys(Keys.ENTER)
        self.assertEqual(self.element("#selected-label").text, "Local marker")
        self.assertEqual(self.element("#bases mark").text, "A")
        self.assertEqual(self.element("#feature-rows [aria-selected=true] button").text, "Local marker")
        self.element("#edit-feature").click()
        label = self.element("#annotation-form [name=label]")
        label.clear()
        label.send_keys("Revised marker")
        self.element("#annotation-form button[value=save]").click()
        self.wait.until(EC.staleness_of(label))
        self.wait.until(lambda driver: "Revised marker" in self.element("#selected-label").text)
        self.element("[data-tab=history]").click()
        self.assertIn("Edited Revised marker", self.element(".os-event").text)
        self.element(".os-event summary").click()
        self.assertIn("Local marker", self.element(".os-event").text)
        self.browser.back()
        self.wait.until(lambda driver: self.element("#feature-rows").is_displayed())
        self.element("#feature-rows button").click()
        self.element("[data-tab=sequence]").click()
        self.assertEqual(self.element("#bases mark").text, "A")

    def test_workspace_create_find_and_confirm_delete(self):
        self.visit("workspace_file", self.own.pk)
        self.element("#new-feature").click()
        label = self.element("#annotation-form input[name=label]")
        label.send_keys("Marker 125")
        self.element("#annotation-form button[value=save]").click()
        self.wait.until(EC.staleness_of(label))
        self.wait.until(lambda driver: "Marker 125" in self.element("#selected-label").text)
        self.element("#os-find").send_keys("Marker 125", Keys.ENTER)
        self.wait.until(lambda driver: self.element("main a[href*='feature=f']")).click()
        self.wait.until(lambda driver: self.element("#selected-label").text == "Marker 125")
        self.element("#edit-feature").click()
        self.element("#delete-feature").click()
        self.browser.switch_to.alert.dismiss()
        self.assertTrue(SequenceFeature.objects.exists())
        delete = self.element("#delete-feature")
        delete.click()
        self.browser.switch_to.alert.accept()
        self.wait.until(EC.staleness_of(delete))
        self.wait.until(lambda driver: not SequenceFeature.objects.exists())
        self.wait.until(lambda driver: "No matching annotations" in self.element("#feature-count").text)

    def test_project_navigation_and_historical_review(self):
        project = Project.objects.create(name="Records", creator=self.viewer)
        project.users.add(self.viewer)
        saved = CloningConstruct.objects.create(name="Historical record", creator=self.viewer)
        saved.users.add(self.viewer)
        self.visit("project_dashboard", project.pk)
        self.element("#add-records").click()
        self.element(f'#project-inventory form[action*="/file/{self.own.pk}/add/"] button').click()
        self.visit("project_dashboard", project.pk)
        self.element(f'#project-inventory a[href="{reverse("workspace_file", args=[self.own.pk])}"]').click()
        self.assertIn(self.own.name, self.element("main h1").text)
        self.element(f'#workspace-rail a[href="{reverse("workspace_history")}"]').click()
        self.assertIn("Historical record", self.element("main").text)
        self.element('main a[href*="/records/construct/"]').click()
        self.assertIn("Historical", self.element("main .os-pad").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "main a[href*='/compare/']"))

    def test_large_sequence_reuses_the_latest_window(self):
        source = SequenceFile.objects.create(
            name="Large", uploaded_by=self.viewer, file_type="fasta",
            file=SimpleUploadedFile("large.fa", b">large\n" + b"A" * 5600 + b"C" * 8000),
        )
        self.browser.get(self.live_server_url + reverse("workspace_file", args=[source.pk])
                         + "?tab=sequence&pageStart=5001")
        self.wait.until(lambda driver: "AAAA" in self.element("#bases").text)
        self.element("#forward-page").click()
        self.wait.until(lambda driver: "CCCC" in self.element("#bases").text)
        self.assertIn("5601", self.element("#sequence-range").text)
        windows = self.browser.execute_script(
            "return performance.getEntriesByType('resource').filter(e=>e.name.includes('/region/')).length"
        )
        self.assertEqual(windows, 1)

    def test_dense_annotations_page_filter_and_select(self):
        SequenceFeature.objects.bulk_create([
            SequenceFeature(sequence_file=self.own, record_id=self.own.name, start=1, end=2,
                            label=f"Marker {i:03d}", created_by=self.viewer, feature_type="custom")
            for i in range(240)
        ])
        self.visit("workspace_file", self.own.pk)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#feature-rows tr")), 30)
        self.element("#more").click()
        self.wait.until(lambda driver: "Marker 030" in self.element("#feature-rows").text)
        self.element("#feature-filter").send_keys("Marker 239")
        self.wait.until(lambda driver: "Marker 239" in self.element("#feature-rows").text)
        self.element("#feature-rows button").click()
        self.assertEqual(self.element("#selected-label").text, "Marker 239")
        self.element("[data-tab=sequence]").click()
        self.wait.until(lambda driver: self.element("#sequence-panel").is_displayed())
        self.assertEqual(self.element("#bases mark").text, "AA")


class WebKitWorkspaceTests(WorkspaceBrowserMixin, StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.browser = webdriver.WebKitGTK(service=WebKitService("/usr/bin/WebKitWebDriver"))
        cls.addClassCleanup(cls.browser.quit)
        cls.browser.set_window_size(1360, 980)
        cls.browser.set_page_load_timeout(20)


class BrowserTests(WorkspaceBrowserMixin, StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        options = webdriver.ChromeOptions()
        options.binary_location = "/usr/bin/chromium"
        # The non-root checks container has no capabilities or external network.
        for flag in ("--headless", "--no-sandbox", "--disable-background-networking", "--window-size=1360,980"):
            options.add_argument(flag)
        cls.browser = webdriver.Chrome(service=Service("/usr/bin/chromedriver"), options=options)
        cls.addClassCleanup(cls.browser.quit)
        cls.browser.set_page_load_timeout(20)

    def choose_assets(self):
        # Use fixed UI choices and a synthetic preview. The real forms, source
        # access checks, signed review, CSRF middleware and JS remain active.
        self.choices = self.enterContext(patch(
            "core.forms.get_detected_enzyme_choices", return_value=[("one", "One"), ("two", "Two")],
        ))
        self.enterContext(patch("core.views.cloning._build_assembly_map_payload", return_value=None))
        self.enterContext(patch("core.views.cloning._build_assembly_visual_preview", return_value=None))
        self.enterContext(patch(
            "core.views.cloning.preview_cloning_construct",
            return_value=SimpleNamespace(is_valid=True, is_circular=False),
        ))
        self.draft = CloningConstruct(
            name="Browser review", detail_display_snapshot={"review": {}, "snapshot_sha256": "a" * 64},
        )
        self.enterContext(patch("core.views.cloning.prepare_cloning_construct", return_value=self.draft))
        self.enterContext(patch("core.services.cloning.prepare_cloning_construct", return_value=self.draft))
        self.visit("cloning_construct_create")
        self.element("#id_name").send_keys(self.draft.name)
        for role, source in (("vector", self.own), ("insert", self.shared)):
            Select(self.element(f"#id_{role}_asset")).select_by_value(
                f"sequence_file:{source.pk}:{source.name}"
            )

    def preview(self):
        self.submit("main button[type=submit]", "#cloning-assembly-preview-form")
        Select(self.element("#id_left_enzyme")).select_by_value("one")
        Select(self.element("#id_right_enzyme")).select_by_value("two")
        self.submit("#cloning-assembly-preview-form button[type=submit]", "[data-cloning-save-form] button")
        self.assertTrue(self.element("[data-cloning-save-form] button").is_enabled())

    def test_edit_locks_save_and_server_rejects_an_outdated_review(self):
        self.choose_assets()
        self.preview()
        save = self.element("[data-cloning-save-form] button")
        result = self.element("[data-cloning-authoritative-preview]")
        warning = self.element("[data-preview-stale]")
        topology = Select(self.element("#id_is_circular"))
        self.assertTrue(result.is_displayed())
        self.assertFalse(warning.is_displayed())
        topology.select_by_value("1")
        self.assertTrue(warning.is_displayed())
        self.assertFalse(save.is_enabled())
        self.assertFalse(result.is_displayed())
        topology.select_by_value("0")
        self.assertFalse(warning.is_displayed())
        self.assertTrue(save.is_displayed() and save.is_enabled())
        self.draft.detail_display_snapshot["snapshot_sha256"] = "b" * 64
        self.submit("[data-cloning-save-form] button", "main [role=alert]")
        self.assertIn("Run preview again", self.element("main").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-cloning-save-form]"))
        self.assertFalse(CloningConstruct.objects.exists())

    def test_search_failure_retains_input_and_allows_clean_retry(self):
        self.choose_assets()
        self.choices.side_effect = SearchUnavailable()
        self.submit("main button[type=submit]", "[data-error-code=search_unavailable]")
        self.assert_status(503)
        self.assertIn("No construct was saved", self.element("[data-error-code=search_unavailable]").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-cloning-save-form], #cloning-map-data"))
        self.assertEqual(self.element("#id_name").get_attribute("value"), self.draft.name)
        self.assertEqual(
            self.element("#id_insert_asset").get_attribute("value"),
            f"sequence_file:{self.shared.pk}:{self.shared.name}",
        )
        self.choices.side_effect = None
        self.preview()
        self.assert_status(200)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-error-code]"))
        self.assertFalse(CloningConstruct.objects.exists())

    def test_revocation_between_preview_and_save_blocks_submission(self):
        self.choose_assets()
        self.preview()
        self.shared.users.remove(self.viewer)
        self.submit("[data-cloning-save-form] button", "main [role=alert]")
        self.assertIn("Selected sequence file is not available", self.element("main").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-cloning-save-form]"))
        self.assertFalse(CloningConstruct.objects.exists())

    def test_shared_file_review_keyboard_filter_and_permission_revocation(self):
        self.visit("sequencefile_list")
        for source, expected in ((self.own, 1), (self.shared, 0)):
            path = reverse("sequencefile_delete", args=[source.pk])
            self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, f'form[action="{path}"]')), expected)
        self.visit("sequencefile_review", self.shared.pk)
        search = self.element("input[type=search]")
        search.send_keys("example", Keys.TAB)
        self.assertEqual(self.browser.switch_to.active_element, self.element("select[name=origin]"))
        self.submit("main form:has(input[type=search]) button", "button[value=save]")
        self.submit("button[value=save]", "button[value=forget]")
        self.assertIn("Use saved filter", self.element("main").text)
        self.shared.users.remove(self.viewer)
        self.element("button[value=forget]").click()
        self.wait.until(lambda driver: driver.execute_script(
            "return document.readyState === 'complete' && performance.getEntriesByType('navigation')[0].responseStatus === 404"
        ))
        self.assert_status(404)
        self.visit("sequencefile_review", self.shared.pk)
        self.assert_status(404)
        self.assertNotIn("shared.fa", self.element("body").text)
