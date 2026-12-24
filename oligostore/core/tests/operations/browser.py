"""Chromium and WebKit regressions on Django's test-only live server."""
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from selenium import webdriver
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.webkitgtk.service import Service as WebKitService
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from core.models import CloningConstruct, PCRProduct, Project, SequenceFeature, SequenceFile
from core.services.search_session import SearchUnavailable
from core.tests.workspace_map_fixture import circular_example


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

    def test_circular_workspace(self):
        source = circular_example(self.viewer)
        url = reverse("workspace_file", args=[source.pk]) + "?tab=map&feature=i5"
        self.browser.get(self.live_server_url + url)
        self.wait.until(lambda driver: self.element("#selected-label").text == "East block")
        if destination := os.environ.get("MAP_SCREENSHOT"):
            self.browser.set_window_size(1580, 1120)
            try:
                self.browser.execute_async_script(
                    "const done=arguments[0]; requestAnimationFrame(()=>requestAnimationFrame(()=>done()));"
                )
                self.assertTrue(self.browser.save_screenshot(destination))
            finally:
                self.browser.set_window_size(1360, 980)
        self.assertIn("930 bp", self.element("#selection-size").text)
        self.assertEqual(self.element("#record-map .map-name").text, "Atlas-04")
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#record-map [data-feature]")), 16)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, '[data-feature="i0"] .map-arrow')), 1)
        # Inspect the browser-generated PNG without saving files on the test runner.
        self.browser.execute_script("""
            const original=HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click=function() {
              window.mapDownload = this.href.slice(0,30);
              HTMLAnchorElement.prototype.click=original;
            };
        """)
        self.element("#export-map").click()
        self.wait.until(lambda driver: driver.execute_script(
            "return window.mapDownload?.startsWith('data:image/png;base64,iVBOR')"
        ))
        self.assertTrue(self.browser.execute_script("""
            const labels=Array.from(document.querySelectorAll('#record-map .outside-label'),
              el=>el.getBoundingClientRect());
            return labels.length>2 && labels.every((r,i)=>labels.slice(i+1).every(s=>
              r.right<=s.left || s.right<=r.left || r.bottom<=s.top || s.bottom<=r.top));
        """))
        self.element("#rotate-right").click()
        self.assertEqual(self.element("#reset-rotation").text, "15°")
        self.assertIn("rotation=15", self.browser.current_url)
        self.assertIn("1381", self.element("#feature-info").text)
        self.element("#zoom-in").click()
        self.assertTrue(self.element("#map-detail").is_displayed())
        self.assertTrue(self.element("#record-map .origin-flag").is_displayed())
        self.element("#fit").click()
        self.assertFalse(self.element("#map-detail").is_displayed())
        self.element('#record-map [data-feature="i0"]').send_keys(Keys.ENTER)
        self.assertIn("596 bp", self.element("#selection-size").text)
        self.assertIn("crosses origin", self.element("#selection-size").text)
        self.assertEqual(self.element("#feature-rows [aria-selected=true] button").text, "Boundary")
        self.wait.until(lambda driver: "6091" == self.element("#bases mark").get_attribute("data-base"))
        self.element("#jump-origin").click()
        self.assertEqual(self.element("#bases mark").get_attribute("data-base"), "1")
        self.element("#expand-map").click()
        self.assertEqual(self.element("#expand-map").get_attribute("aria-pressed"), "true")
        self.element("#expand-map").send_keys(Keys.ESCAPE)
        self.assertEqual(self.element("#expand-map").get_attribute("aria-pressed"), "false")
        self.browser.refresh()
        self.assertEqual(self.element("#reset-rotation").text, "15°")
        self.assertIn("596 bp", self.element("#selection-size").text)
        self.element("#map-legend input").click()
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, '[data-feature="i0"]'))
        self.element("#feature-filter").send_keys("Index A")
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#record-map [data-feature]")), 1)

    def test_window_report_review_is_local_and_never_claims_absence(self):
        source = circular_example(self.viewer)
        rows = [dict(enzyme=f"Example {i}", start=11+i, end=12+i) for i in range(28)]
        rows[0]["enzyme"] = "<em>Sample</em>"
        for i, start in [(2, 585), (20, 580), (21, 490), (22, 480), (23, 380), (24, 283), (25, 181)]:
            rows[i].update(start=start, end=start+1)
        report = self.enterContext(patch("core.views.workspace_files.extract_restriction_sites_in_range",
                                        side_effect=[rows, [], rows, None]))
        self.visit("workspace_file", source.pk)
        self.assertEqual(report.call_count, 0)
        self.element("[data-tab=restrictions]").click()
        self.wait.until(lambda driver: "25 of 28" in self.element("#report-count").text)
        self.assertIn("1–600", self.element("#report-scope").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "#sites em"))
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "#record-map em"))
        def intervals():
            return self.browser.find_elements(By.CSS_SELECTOR, "#record-map .report-interval")
        self.assertEqual(len(intervals()), 25)
        self.assertIn("page 1/2", self.element(".report-caption").text)
        self.element("#report-next").click()
        self.assertIn("26–28", self.element("#report-count").text)
        self.assertEqual(len(intervals()), 3)
        self.assertIn("page 2/2", self.element(".report-caption").text)
        self.element("#report-query").send_keys("example 2")
        Select(self.element("#report-order")).select_by_value("reverse")
        self.assertEqual(self.element("#sites td").text, "Example 27")
        self.element("#sites button").click()
        self.assertEqual(self.element("#selected-label").text, "Example 27")
        self.assertEqual(self.element("#select-range [name=start]").get_attribute("value"), "38")
        self.assertEqual(len(intervals()), 9)
        self.assertIn("Example 27", self.element("#record-map .report-target.is-selected title").get_attribute("textContent"))
        if destination := os.environ.get("REPORT_SCREENSHOT"):
            self.browser.set_window_size(1580, 1200)
            try:
                self.browser.execute_async_script(
                    "const done=arguments[0]; requestAnimationFrame(()=>requestAnimationFrame(()=>done()));"
                )
                self.assertTrue(self.browser.save_screenshot(destination))
            finally:
                self.browser.set_window_size(1360, 980)
        self.element("#report-query").send_keys("zz")
        self.assertIn("match this filter", self.element("#report-status").text)
        self.assertFalse(intervals())
        self.element("#report-clear").click()
        self.assertEqual(report.call_count, 1)
        self.element("#next").click()
        self.wait.until(lambda driver: "No rows returned" in self.element("#report-status").text)
        self.assertFalse(intervals())
        self.assertIn("cannot establish absence", self.element("#report-limit").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "#sites tr"))
        self.element("#previous").click()
        self.wait.until(lambda driver: "25 of 28" in self.element("#report-count").text)
        self.element("#report-query").send_keys("sample")
        self.element("[data-tab=map]").click()
        self.assertFalse(intervals())
        self.browser.back()
        self.wait.until(lambda driver: "Report unavailable" in self.element("#report-status").text)
        self.assertEqual(self.element("#report-query").get_attribute("value"), "sample")
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "#sites tr"))
        self.assertFalse(intervals())

    def test_report_marker_navigation_and_visibility(self):
        source = circular_example(self.viewer)
        rows = [dict(enzyme="Alpha", start=45, end=50), dict(enzyme="Beta", start=45, end=50),
                dict(enzyme="Gamma", start=498, end=507)]
        report = self.enterContext(patch("core.views.workspace_files.extract_restriction_sites_in_range",
                                        return_value=rows))
        self.browser.get(self.live_server_url + reverse("workspace_file", args=[source.pk]) + "?tab=restrictions")
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#record-map [data-report]")))
        marker = '#record-map [data-report="0"]'
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#record-map [data-report]")), 2)
        self.element(marker).send_keys(Keys.ENTER)
        self.assertEqual(self.element("#selected-label").text, "Alpha")
        self.element(marker).send_keys(Keys.SPACE)
        self.assertEqual(self.element("#selected-label").text, "Beta")
        self.assertIn("Beta", self.element("#sites [aria-selected=true]").text)
        self.assertEqual(self.element(marker).get_attribute("aria-pressed"), "true")
        before = self.element(marker + " circle").get_attribute("cx")
        self.element("#rotate-right").click()
        self.assertNotEqual(before, self.element(marker + " circle").get_attribute("cx"))
        self.assertEqual(self.element("#select-range [name=start]").get_attribute("value"), "45")
        self.element("#report-visible").click()
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, ".report-target, .report-window"))
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#record-map [data-feature]")), 16)
        self.assertIn("reportLayer=off", self.browser.current_url)
        self.element("#report-visible").click()
        self.element('#record-map [data-report="2"] .report-symbol').click()
        self.assertEqual(self.element("#selected-label").text, "Gamma")
        self.assertIn("Gamma", self.element("#sites [aria-selected=true]").text)
        self.assertEqual(report.call_count, 1)
        self.element("#show-bases").click()
        self.wait.until(lambda driver: self.element("#bases mark").get_attribute("data-base") == "498")
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, ".report-target"))

    def test_late_window_response_cannot_restore_previous_markers(self):
        source = circular_example(self.viewer)
        self.visit("workspace_file", source.pk)
        # Return the first synthetic response last, even if its signal was aborted.
        self.browser.execute_script("""
            const fetchOriginal=window.fetch;
            window.fetch=(url,options)=>{
              const params=new URL(url,location.href).searchParams;
              if(params.get('sites')!=='1') return fetchOriginal(url,options);
              const start=Number(params.get('start'));
              const reply={ok:true,json:async()=>({sites:[{enzyme:'Row '+start,start,end:start+1}]})};
              if(start!==1) return Promise.resolve(reply);
              return new Promise(resolve=>{window.finishOldWindow=()=>resolve(reply);});
            };
        """)
        self.element("[data-tab=restrictions]").click()
        self.wait.until(lambda driver: driver.execute_script("return !!window.finishOldWindow"))
        self.element("#next").click()
        self.wait.until(lambda driver: "Row 601" in self.element("#sites").text)
        self.browser.execute_async_script("""
            const done=arguments[0];
            window.finishOldWindow();
            requestAnimationFrame(()=>requestAnimationFrame(()=>done()));
        """)
        self.assertIn("Row 601", self.element("[data-report]").get_attribute("aria-label"))
        self.assertIn("Row 601", self.element("#sites").text)
        self.assertIn("601–1200", self.element(".report-caption").text)

    def test_linear_report_keeps_table_without_circular_markers(self):
        self.enterContext(patch("core.views.workspace_files.extract_restriction_sites_in_range",
                                return_value=[dict(enzyme="Example", start=1, end=2)]))
        self.visit("workspace_file", self.own.pk)
        self.element("[data-tab=restrictions]").click()
        self.wait.until(lambda driver: "Example" in self.element("#sites").text)
        self.assertFalse(self.element("#map-panel").is_displayed())
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "#report-visible, .report-target"))

    def test_saved_product_directory(self):
        source = circular_example(self.viewer)
        item = PCRProduct.objects.create(creator=self.viewer, sequence_file=source, record_id="Atlas-04",
                                         name="Sample record", start=1, end=3, sequence="NNN")
        project = Project.objects.create(name="Record collection", creator=self.viewer)
        project.users.add(self.viewer)
        project.pcr_products.add(item)
        self.visit("workspace_file", source.pk)
        self.element("[data-tab=products]").click()
        self.wait.until(lambda driver: "Record collection" in self.element("#products-rows").text)
        self.assertIn("original file revision was not recorded", self.element("#saved-products").text)
        if destination := os.environ.get("DIRECTORY_SCREENSHOT"):
            self.assertTrue(self.browser.save_screenshot(destination))
        self.element("#products-query").send_keys("missing")
        self.wait.until(lambda driver: "No saved names" in self.element("#products-status").text)
        field = self.element("#products-query")
        field.clear()
        field.send_keys("Sample")
        self.assertEqual(field.get_attribute("value"), "Sample")
        self.wait.until(lambda driver: "Sample record" in self.element("#products-rows").text)
        self.element("#products-rows td:first-child a").click()
        self.assertIn("Sample record", self.element("main h1").text)
        self.assertIn("Record collection", self.element(".os-graph").text)
        self.assertEqual(PCRProduct.objects.count(), 1)

    def test_saved_product_map(self):
        source = circular_example(self.viewer)
        project = Project.objects.create(name="Atlas collection", creator=self.viewer)
        project.users.add(self.viewer)
        for label, start, end, size in [
            ("Legacy copy", 6200, 6900, 701), ("West", 3900, 5260, 1361),
            ("South", 2770, 4430, 1661), ("East", 990, 2400, 1411),
            ("North", 310, 1610, 1301), ("Boundary", 5670, 680, 1411),
        ]:
            item = PCRProduct.objects.create(creator=self.viewer, sequence_file=source, record_id="Atlas-04",
                                             name=label, start=start, end=end, sequence="N"*size)
            project.pcr_products.add(item)
        self.visit("workspace_file", source.pk)
        self.element('#record-map [data-feature="i0"]').send_keys(Keys.ENTER)
        original = self.element("#selected-label").text
        self.browser.execute_script("""
            const fetch = window.fetch;
            window.requests = 0;
            window.fetch = (...args) => { window.requests++; return fetch(...args); };
        """)
        self.element("[data-tab=products]").click()
        marker = f'#record-map [data-product="{item.pk}"]'
        self.wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, marker)))
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "[data-product]")), 5)
        self.assertIn("Outside current bounds", self.element("#products-rows").text)
        self.assertIn("unverified", self.element(".product-caption:last-of-type").text)
        self.assertFalse(self.element("#select-range").is_displayed())
        self.assertFalse(self.element("#map-legend").is_displayed())
        self.element(marker).send_keys(Keys.ENTER)
        self.assertIn("5670–680 · crosses origin", self.element("#product-summary").text)
        self.assertIn("Atlas collection", self.element("#product-summary").text)
        self.assertIn("Boundary", self.element("#products-rows [aria-selected=true]").text)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, ".selection-arcs path")), 1)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, ".selection-arcs circle")), 2)
        self.assertIn(f"product={item.pk}", self.browser.current_url)
        if destination := os.environ.get("PRODUCT_SCREENSHOT"):
            self.browser.set_window_size(1580, 1220)
            self.browser.execute_async_script("const done=arguments[0]; requestAnimationFrame(()=>requestAnimationFrame(()=>done()));")
            self.assertTrue(self.browser.save_screenshot(destination))
            self.browser.set_window_size(1360, 980)
        self.element("#rotate-right").click()
        self.assertEqual(self.element(marker).get_attribute("aria-pressed"), "true")
        self.element("#expand-map").click()
        self.assertIn("map-focus", self.element("#viewer-grid").get_attribute("class"))
        self.element("#products-visible").click()
        self.assertNotIn("map-focus", self.element("#viewer-grid").get_attribute("class"))
        self.assertFalse(self.element("#map-panel").is_displayed())
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-product]"))
        self.element("#products-rows tr:nth-child(2) button").click()
        self.element("#products-visible").click()
        self.assertIn("North", self.element("#product-summary").text)
        self.assertIn("North", self.element("[data-product][aria-pressed=true]").get_attribute("aria-label"))
        self.assertEqual(self.browser.execute_script("return window.requests"), 1)
        self.element("[data-tab=map]").click()
        self.assertEqual(self.element("#selected-label").text, original)
        self.assertTrue(self.element("#map-legend").is_displayed())
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-product]"))
        self.browser.back()
        self.wait.until(lambda driver: "North" in self.element("#product-summary").text)
        self.element("#products-query").send_keys("Legacy")
        self.wait.until(lambda driver: "1 total" in self.element("#products-count").text)
        self.assertFalse(self.element("#map-panel").is_displayed())
        self.assertFalse(self.element("#product-review").is_displayed())
        self.assertNotIn("product=", self.browser.current_url)

    def test_saved_product_map_drops_stale_pages_and_revoked_records(self):
        source = circular_example(self.viewer)
        PCRProduct.objects.bulk_create([
            PCRProduct(creator=self.viewer, sequence_file=source, record_id="Atlas-04",
                       name=f"Item {i:02}", start=1, end=50, sequence="N"*50, length=50)
            for i in range(21)
        ])
        self.visit("workspace_file", source.pk)
        self.browser.execute_script("""
            const fetch = window.fetch;
            window.fetch = async (url, opts) => {
              const response = await fetch(url);
              if (!window.releasePage) {
                const result = await response.json();
                return new Promise(resolve=>{
                  window.releasePage = ()=>resolve({ok:true,json:async()=>result});
                });
              }
              return response;
            };
        """)
        self.element("[data-tab=products]").click()
        self.wait.until(lambda driver: driver.execute_script("return !!window.releasePage"))
        self.element("#products-query").send_keys("Item 00")
        self.wait.until(lambda driver: "1 total" in self.element("#products-count").text)
        self.browser.execute_async_script("""
            const done=arguments[0];
            window.releasePage();
            requestAnimationFrame(()=>requestAnimationFrame(()=>done()));
        """)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "[data-product]")), 1)
        self.assertIn("Filtered intervals", self.element(".product-caption").text)
        self.element("#products-rows button").click()
        self.assertIn("Item 00", self.element("#product-summary").text)
        self.element("[data-tab=map]").click()
        source.uploaded_by = User.objects.create_user(username="replacement")
        source.save(update_fields=["uploaded_by"])
        source.users.clear()
        self.browser.back()
        self.wait.until(lambda driver: "unavailable" in self.element("#products-status").text)
        self.assertFalse(self.browser.find_elements(By.CSS_SELECTOR, "[data-product], #products-rows tr"))
        self.assertFalse(self.element("#product-review").is_displayed())

    def test_drag_rotated_interval(self):
        source = circular_example(self.viewer)
        self.visit("workspace_file", source.pk)
        self.element("#rotate-right").click()
        svg = self.element("#record-map")
        radius = float(self.element("#record-map circle[stroke]").get_attribute("r"))
        # Drag from twelve to three o'clock with the origin rotated 15 degrees.
        ActionChains(self.browser).move_to_element_with_offset(svg, 0, -round(radius)).click_and_hold().move_by_offset(
            round(radius), round(radius)
        ).release().perform()
        self.wait.until(lambda driver: "crosses origin" in self.element("#selection-size").text)
        self.assertAlmostEqual(int(self.element("#select-range [name=start]").get_attribute("value")), 6134, delta=30)
        self.assertAlmostEqual(int(self.element("#select-range [name=end]").get_attribute("value")), 1334, delta=30)
        self.assertEqual(len(self.browser.find_elements(By.CSS_SELECTOR, "#record-map .selection-arcs path")), 2)
        self.element("#toggle-bases").click()
        self.assertFalse(self.element("#bases").is_displayed())
        self.element("#show-bases").click()
        self.wait.until(lambda driver: self.element("#bases mark").is_displayed())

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
        add = self.element(f'#project-inventory form[action*="/file/{self.own.pk}/add/"] button')
        add.click()
        self.wait.until(EC.staleness_of(add))
        self.wait.until(EC.element_to_be_clickable((By.LINK_TEXT, "Back to inventory"))).click()
        self.wait.until(EC.presence_of_element_located((By.ID, "add-records")))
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
        self.wait.until(lambda driver: self.element("#selected-label").text == "Marker 239")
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
