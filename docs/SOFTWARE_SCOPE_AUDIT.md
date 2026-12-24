# Oligostore software scope audit

Reviewed `codex/assembly-audit` at `0f66e46` on 23 December 2026.
Updated on 24 December 2026 after the high- and medium-priority fixes. The
[assembly audit](CODEX_ASSEMBLY_AUDIT.md) tracks the original findings separately.

## High-priority fixes completed

* **Archive retention** (`b3fa5c2`). All four [construct source relationships](../oligostore/core/models.py#L396) now use Django's `PROTECT`. A [PCR product](../oligostore/core/models.py#L275) also protects its parent file. This covers legacy records and dependencies across owners. File and product pages show a generic warning to owners. A direct POST rechecks protection even when the page is stale.
* **Storage safety** (`147cf0f`). [File deletion](../oligostore/core/services/file_deletion.py) records pending work in the deletion transaction. The app removes bytes only after commit and checks for remaining file references. Failed work can be retried with [the cleanup command](../oligostore/core/management/commands/retry_file_deletions.py). See [retention and deletion](../README.md#retention-and-deletion) for deployment and recovery.
* **Owner-only POST** (`333b1b6`). [Primer](../oligostore/core/views/primers.py#L117) and [primer pair](../oligostore/core/views/primerpairs.py#L327) deletion use CSRF-protected POST buttons. A saved pair protects either primer across single, bulk and linear-view deletions. The linear view rolls back feature removal on a conflict.

Verified archives retain their own sharing permissions. Removing source access
does not withdraw a shared archive. Removing construct access blocks detail,
linear view, download and file save. The protection above applies to database
relationships. Keep separate backups of media and named templates.

## Medium-priority fixes completed

* **Cache invalidation** (`9a85454`). A replacement with the same path, size and timestamp reproduced the stale save. The [record cache](../oligostore/core/services/sequence_records.py) now compares and parses the same bytes. Inputs over 1 MiB bypass the cache. A changed source invalidates the previous review.
* **Duplicate submissions** (`967a050`). Each [signed preview](../oligostore/core/services/preview_revision.py) carries a fresh ID. A database uniqueness constraint prevents duplicate inserts. [Concurrent retry tests](../oligostore/core/tests/test_submissions.py) verify that two callers receive the same record, a separate review can save identical content and a retry cannot restore revoked access.
* **Archive detection** (`f4f5cb3`). [Archive verification](../oligostore/core/services/construct_archive.py) compares the snapshot with a separate version field. Missing or inconsistent marked snapshots block display and export. The [upgrade test](../oligostore/core/tests/test_archive_migration.py) checks historical, versioned and ambiguous records. Complete loss before migration cannot be identified without independent evidence.

## Additional software improvements

* **Import report** (`68f3b80`). The [file review](../oligostore/core/services/file_review.py) inventories parser results and missing metadata without converting or writing the original upload. It reports the current format because earlier format selections were never stored.
* **Split review** (`db8caa2`). The [record and annotation view](../oligostore/core/templates/core/sequencefile_review.html) supports keyboard navigation, annotation search, origin filters and one saved filter per file in the current session. Repeated identifiers hide ambiguous local annotations.
* **Revision comparison** (`2fc2112`). The [comparison](../oligostore/core/services/revision_comparison.py) shows differing fields for two accessible, verified archives. The database has no revision lineage.
* **Archive check** (`f614dd4`). The [read-only command](../oligostore/core/management/commands/check_archives.py) counts verified, historical and damaged records. It can optionally report affected IDs.

See the [review guide](../README.md#reviewing-files-and-archives) for controls, limitations and commands.

## Product scope and licensing

Both [SnapGene](https://www.snapgene.com/series/snapgene-tour) and
[Benchling](https://help.benchling.com/hc/en-us/articles/39656605989901-Create-assemblies-with-the-assembly-wizard)
advertise Golden Gate support. Their main applications are proprietary.
SnapGene offers [free Viewer access and paid licenses](https://www.snapgene.com/pricing)
under [vendor terms](https://www.snapgene.com/legal/terms-of-service).
[Benchling's terms](https://www.benchling.com/terms-of-service) restrict copying,
modification and access to source code. Oligostore contains a [GPLv3 license file](../LICENSE).
Evaluate third-party components individually before introducing dependencies.

## Operational improvements

* **Backup and restore** (`008ac9c`). The [rehearsal](../oligostore/core/tests/operations/restore.py) restores a PostgreSQL 15 dump and a matching copy of synthetic media to new locations. It verifies file hashes, content, archive integrity, sharing, denial of access and pending cleanup after changing the originals.
* **Browser regressions** (`107fc22`). The [Chromium tests](../oligostore/core/tests/operations/browser.py) exercise stale state and server rejection, error recovery, permission changes and keyboard interaction with real Django requests. The preview response is simulated for these tests.

The [operations stack](../docker-compose.operations.yml) uses temporary
storage and an internal network. The [CI job](../.github/workflows/tests.yml)
runs it separately from standard test discovery. No private media is required.
See the [local commands](../README.md#backup-and-restore-rehearsal-and-browser-tests).

These are software and data-management changes. Golden Gate simulation,
automatic fragment or orientation selection, junction optimization and
experimental design remain outside this work. The availability or license
of a reference application does not establish the safety of a proposed use.

## Saved-record follow-up

* **Source permissions** (`051d164`). [Saved-record queries](../oligostore/core/services/construct_reads.py) use archived source names for display and search. Older records require current access to linked files, products and parent files. Owners retain the delete action.
* **Archive consistency** (`b489b58`). The shared archive check validates source metadata and [display sections](../oligostore/core/services/construct_display.py) before display, comparison or export. It also runs in `check_archives`.
* **Historical labels** (`6f25ddf`). List and detail pages distinguish archived and historical results. Historical detail and linear views explain that annotations can change.

## Verification

All 218 Django tests passed with local media enabled. In the clean image,
212 passed and six private-media tests were skipped. Model tests now keep
synthetic uploads in temporary storage. All eight JavaScript tests passed.
Django reported no system issues or migration drift.
The separate recovery test and four Chromium tests passed five times in succession
locally. Hosted execution remains unverified.
The [review tests](../oligostore/core/tests/test_review.py) use temporary
uploads. Django client tests cover filtering, saves, access revocation and comparison.
The local archive check found one verified record and no damaged records.
Migrations 0006–0010 were applied to the local development database.
The upgrade test verified that migration 0010 preserves stored snapshots.
The [deletion tests](../oligostore/core/tests/test_deletion.py) use isolated
test records and temporary storage.

```bash
docker compose exec -T -e OLIGOSTORE_TEST_LOCAL_MEDIA=1 web python -W "error:Function deprecated" manage.py test
node --test oligostore/static/js/cloning_assembly_state.test.js
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py makemigrations --check --dry-run
docker compose exec -T web python manage.py migrate --check
docker compose -f docker-compose.operations.yml up --build --abort-on-container-exit --exit-code-from checks --attach checks
docker compose -f docker-compose.operations.yml down
```
