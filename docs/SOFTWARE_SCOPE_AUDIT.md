# Oligostore software scope audit

Reviewed `codex/assembly-audit` at `0f66e46` on 23 December 2026.
Updated on 24 December 2026 after the high-priority fixes. The
[assembly audit](CODEX_ASSEMBLY_AUDIT.md) tracks the original findings separately.

## High-priority fixes completed

* **Archive retention** (`b3fa5c2`). All four [construct source relationships](../oligostore/core/models.py#L396) now use Django's `PROTECT`. A [PCR product](../oligostore/core/models.py#L275) also protects its parent file. This covers legacy records and dependencies across owners. File and product pages show a generic warning to owners. A direct POST rechecks protection even when the page is stale.
* **Storage safety** (`147cf0f`). [File deletion](../oligostore/core/services/file_deletion.py) records pending work in the deletion transaction. The app removes bytes only after commit and checks for remaining file references. Failed work can be retried with [the cleanup command](../oligostore/core/management/commands/retry_file_deletions.py). See [retention and deletion](../README.md#retention-and-deletion) for deployment and recovery.
* **Owner-only POST** (`333b1b6`). [Primer](../oligostore/core/views/primers.py#L117) and [primer pair](../oligostore/core/views/primerpairs.py#L327) deletion use CSRF-protected POST buttons. A saved pair protects either primer across single, bulk and linear-view deletions. The linear view rolls back feature removal on a conflict.

Verified archives retain their own sharing permissions. Removing source access
does not withdraw a shared archive. Removing construct access blocks detail,
linear view, download and file save. The protection above applies to database
relationships. Keep separate backups of media and named templates.

## Remaining work

| Priority | Evidence in this checkout | Recommended change and acceptance test |
| --- | --- | --- |
| Medium | [The parsed record cache](../oligostore/core/services/sequence_records.py#L33) keys records by path, format, modification time and loader. The [review](../oligostore/core/services/preview_revision.py#L9) hashes the loaded data. | Test replacing a temporary file at the same path while preserving its timestamp. Confirm that a new request detects different content and rejects the previous review. This is a risk identified by inspection, not a reproduced failure. |
| Medium | [The save service](../oligostore/core/services/cloning.py#L3234) checks a review token and inserts a row. The token describes reviewed content, with no distinct submission identity. | Test double-clicks and concurrent retries. If duplicate records are unintended, issue a separate per-submission ID and enforce uniqueness in the database. A deliberate new submission must still allow the same content. |
| Medium | [Archive detection](../oligostore/core/services/construct_archive.py#L35) uses keys inside the snapshot itself. Partial damage is detected, but losing all archive keys can look like an older record. | Consider an independent archive-format marker. Test complete snapshot loss as well as partial loss. Preserve genuine historical records and avoid guessing the version of ambiguous rows during migration. |

## Product scope and licensing

Both [SnapGene](https://www.snapgene.com/series/snapgene-tour) and
[Benchling](https://help.benchling.com/hc/en-us/articles/39656605989901-Create-assemblies-with-the-assembly-wizard)
advertise Golden Gate support. Their main applications are proprietary.
SnapGene offers [free Viewer access and paid licenses](https://www.snapgene.com/pricing)
under [vendor terms](https://www.snapgene.com/legal/terms-of-service).
[Benchling's terms](https://www.benchling.com/terms-of-service) restrict copying,
modification and access to source code. Oligostore contains a [GPLv3 license file](../LICENSE).
Evaluate third-party components individually before introducing dependencies.

The following work can proceed independently in Oligostore.

* **File compatibility.** The [file model](../oligostore/core/models.py#L62) already lists FASTA, GenBank and SnapGene input. Add a read-only import report with original file type, record count, missing metadata and unsupported fields. Preserve originals. Use redistributable fixtures and document any lossy conversions.
* **Review experience.** Add a split view for existing records, keyboard navigation, annotation search, saved filters and a revision comparison showing changed fields. Keep imported content distinct from locally reviewed records.
* **History and operations.** Provide a read-only archive check, backup and restore tests, and an isolated upgrade rehearsal. Add browser coverage for stale previews, error recovery and permissions. Keep private media out of [hosted CI](../.github/workflows/tests.yml).

These are software and data-management changes. Golden Gate simulation,
automatic fragment or orientation selection, junction optimization and
experimental design remain outside this work. The availability or license
of a reference application does not establish the safety of a proposed use.

## Verification

All 195 Django tests passed with local media enabled. All eight JavaScript
tests passed. Django reported no system issues or migration drift.
Migrations 0006–0008 were applied to the local development database.
PostgreSQL added the cleanup table and index without rewriting saved records.
The [deletion tests](../oligostore/core/tests/test_deletion.py) use isolated
test records and temporary storage.

```bash
docker compose exec -T -e OLIGOSTORE_TEST_LOCAL_MEDIA=1 web python -W "error:Function deprecated" manage.py test
node --test oligostore/static/js/cloning_assembly_state.test.js
docker compose exec -T web python manage.py check
docker compose exec -T web python manage.py makemigrations --check --dry-run
docker compose exec -T web python manage.py migrate --check
```
