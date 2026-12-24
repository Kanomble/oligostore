# oligostore

`oligostore` is a Django + Docker application for managing oligonucleotides, including primers, primer pairs, projects, and sequence files.

## What the Tool Does

- Manage primers and primer pairs
- Group laboratory work into projects
- Upload and associate sequence files with projects
- Run sequence and primer-binding analysis workflows
- Export selected primers and primer pairs

## Laboratory workspace

After signing in, use the left navigation or press `/` to search. **Sequence
files → Open record** opens the integrated viewer. Circular records open
on the map. Rotate the display, drag clockwise across the origin, or select
an annotation and use **View sequence** to inspect the same coordinates.
**Focus** expands the work area and **PNG** downloads the current map.
See the [map controls and example screenshots](docs/WORKSPACE.md#map-sequence-and-annotations).
**+ Annotation** saves an owner-authored local note.
Existing linear and circular analysis pages remain available.

**Restrictions** shows the current report beside the map on circular
records. Select a diamond or a row to inspect the same reported interval.
The [overlay](docs/screenshots/map-report.png) follows the filtered table page.
It covers a linear window of up to 600 bases and can miss results at the
window edges and circular origin. Diamonds mark interval centers only.

**PCR records** lists accessible stored products referencing the selected
file and identifier. On circular records, select a [saved interval](docs/screenshots/map-products.png)
on the map or in the table to review its owner, date, length and project links.
The map uses the current scale. The original source revision and topology
are unknown. **Primers** shows recording dates on saved analysis
rows. See [reviewing existing results](docs/WORKSPACE.md#reviewing-existing-results)
for the scope and provenance of these records.

Search uses a persistent PostgreSQL index for imported identifiers and
annotations. Access checks and local notes stay live. For files with more than 200 records, enter
a record number or exact identifier. Dense annotations load in pages.
The [performance notes](docs/WORKSPACE.md#large-files-and-search) explain
the temporary storage limits and how the viewer checks freshness.

Open a project and use **Add records** to link existing items. Removing
a link keeps the record. Project access never grants access to the linked
items. **History** lists verified archives, legacy records, import reports
and recent changes. Open a record to explore its current relationships.

See the [workspace guide and technical report](docs/WORKSPACE.md) for
coordinates, permissions, upgrade details, test coverage and limitations.

## Quick Start (Development)

### 1. Create `.env`

Create a `.env` file in the project root with at least:

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
POSTGRES_DB=oligostore
POSTGRES_USER=oligostore
POSTGRES_PASSWORD=oligostore
POSTGRES_HOST=db
POSTGRES_PORT=5432
```

### 2. Start services

```bash
docker compose up --build
```

### 3. Run migrations and create an admin user

In a second terminal:

```bash
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

The repository includes core migrations through 0012. For an existing
installation, back up the database and compare `python manage.py showmigrations core`
and `python manage.py migrate --plan` inside the web container with the deployed
migration files. If the names and schema match, apply pending migrations normally.
If the installation generated a different history, reconcile it against a copy
of the database before upgrading. Do not reset the database or blindly fake migrations.

Migration `0012_workspace_search` enables PostgreSQL `pg_trgm` and creates
the search tables. If the migration role cannot install extensions, have
the database administrator enable `pg_trgm` in the application database
first. To prepare existing uploads after migration or a media restore, run

```bash
docker compose exec web python manage.py index_workspace
```

Search also indexes missing or changed files on demand. Compose sets
`WORKSPACE_CACHE_URL` to a dedicated, temporary Redis service for the
viewer. Recreate existing application containers with the updated Compose
configuration to pick up that setting. Outside Compose, leave the variable
empty for worker-local caching or point it at a trusted, private Redis
instance separate from the task broker. See the [limits and checks](docs/WORKSPACE.md#large-files-and-search).

### 4. Open the app

Open `http://localhost:8000`.

## Reviewing files and archives

Open **Sequence files → Import report** to inspect an upload without
changing it. The report shows the stored filename, current parser format,
record count, missing metadata, repeated identifiers and extra fields the
overview does not display. The app does not track earlier format selections.
Parser warnings are counted. A field discarded by the parser cannot be
listed, and an export may omit information present in the original file.

Choose a record and select **Open**, or use the previous and next links.
Tab moves between controls. Arrow keys move through the record selector.
Search labels, types and descriptions on the selected record, and filter
by imported or local origin. Annotations without usable locations are
omitted. Local annotations are hidden for repeated record identifiers.
**Save applied filter** remembers the current search and origin for this
file in the session. The session keeps the last 20 files with saved filters.
Use **Clear** to reset the current view or **Forget filter** to remove the
saved choice.

From an archived construct's detail page, choose **Compare revisions**.
Pick another accessible archive by name to compare metadata and checksums.
Both records must pass verification. The page shows differing fields and
does not infer ancestry or perform sequence alignment.

Administrators can verify stored archives without opening source files or
writing to the database.

```bash
docker compose exec -T web python manage.py check_archives
docker compose exec -T web python manage.py check_archives --show-ids
docker compose exec -T web python manage.py check_archives --id 42
```

The command checks all records unless given a single ID. It reports
historical rows separately and exits with an error for damaged archives
or an unknown ID. The optional ID list identifies records to investigate.
Use a known good backup for recovery.

## Construct validation and historical data

Choose the exact records, set the plan fields and run **Preview Assembly**.
The map checkboxes control the display independently. Click a map region or
focus it and press Enter or Space to inspect it. Where the server provides
fragment options, use the form selectors and preview again after editing.
Changing the plan clears dependent choices. The selection IDs are specific
to the user, source content, role and available options.

If the search backend fails, the wizard returns HTTP 503 with
`search_unavailable` and discards partial results. Retry the request to run
a fresh search. A completed search with no matches still shows an empty list.

The save request must include the server-issued preview token. The server
rechecks source access and compares the reviewed plan, source checksums and
result with the current request. If the review is stale, run preview again.
Existing clients must submit the current form values, including the opaque
choice IDs. Python callers of `create_cloning_construct` and
`save_cloning_construct` must also supply `preview_token`.

Each preview includes a fresh signed submission ID in its token. Retrying
the same save returns the existing accessible record after rechecking the
review and permissions. Run a fresh preview to save a second copy with
identical content. Migration 0009 adds a unique ID for these submissions.
Earlier records have no ID. Deleting a record also removes its ID, so a
still-valid request can create the record again after deletion.

The parsed record cache now compares exact input bytes, even when a
replacement file has the same size and timestamp. Each lookup reads the
file. Up to eight inputs of at most 1 MiB each are cached per process.
Larger files are parsed directly on each request.

New records keep the reviewed GenBank text in the existing JSON snapshot.
The detail page shows the input and export checksums under **Source revisions
and export**. Downloads, the linear view and saved sequence files use the
archive. **Archived** in the list indicates that stored data is present.
Opening, comparing, exporting and running `check_archives` check the plan,
source references, sequence, length, topology and export. They also check
the types of stored display fields and the format of source checksums.
These checks do not read current source files. Version 2 also checksums
the display metadata.
Migration 0010 stores the archive version separately from the snapshot.
It copies declared versions 1 and 2, flags unknown archive evidence with
zero and leaves unmarked historical records unchanged. A missing snapshot
on a marked record blocks display and export. If all archive evidence was
already lost before migration, the app cannot distinguish that record from
a historical one. Run preview again for any forms open before this update.

An inconsistent record shows **Archive unavailable** and cannot be exported.
Restore the affected record from a known good backup. The checksums detect
inconsistencies but do not authenticate database edits. Keep independent backups.

### Retention and deletion

Apply migrations 0006–0008 before serving deletion requests. Migration 0006 adds
the storage cleanup queue. The next two change Django's deletion rules without
rewriting saved records. Restart all application processes with the updated code.

The app blocks deletion of a file or PCR product referenced by any saved
construct, including legacy records. A PCR product also protects its parent
file. A saved primer pair protects both primers. This applies across owners.
Remove dependencies explicitly before deleting a source. The UI explains
blocked deletions without listing other users' records. Primer and primer
pair deletion requires the owner's POST with a CSRF token.

Verified archives keep their own sharing permissions. Removing source access
does not revoke access to an already shared archive. Remove access to the
construct separately. Copies already exported remain independent. Archive
labels and search use names saved at review time, so later renames stay
private even if the construct is still shared.

For records without an archive, opening, reviewing or exporting requires
current access to every linked file, product and product parent file.
If access is missing, the list shows **Source access required** and hides
source labels and links. The owner can still delete the saved record.
Restoring source access makes the record available again.

When an owner deletes a sequence file, the app records the storage path in
the same transaction and removes the bytes after commit. If storage is down,
the pending entry survives. After restoring storage, retry with

```bash
docker compose exec -T web python manage.py retry_file_deletions
```

The command skips paths still referenced by a file record. It exits with
an error if storage cleanup fails again. Retries are manual. Keep the same
media storage configuration until the queue is empty.

The interactive view limits each source to 100,000 bases and displays up to
12 overlays and 500 markers per map. Excess markers hide the affected map
instead of displaying partial data. Limits apply after parsing. They do not
bound upload size or every internal computation.

New two-enzyme previews without junction evidence show **Unsupported**, return
no sequence and cannot be saved. The server checks the request even when the
save form is bypassed. A passing preview only describes the software checks.

New saves record a validation version in the existing display snapshot. For
older two-enzyme records marked valid, the list and detail pages show **Legacy
unverified** unless the saved messages document a generated-end check. This
conservative rule may flag records with incomplete history. Stored sequences,
messages and flags remain unchanged. Other records marked valid without an
archive show **Historical**. The detail and linear views warn that exports
use current sources, whose annotations may have changed. Export requires
exact sequence reproduction and labels unverified records in the GenBank
comment.

The simulator still has the geometry, orientation, automatic selection and
annotation limitations listed in [the assembly audit](docs/CODEX_ASSEMBLY_AUDIT.md).
The archive preserves existing output without correcting its feature positions.
Golden Gate and ordered multi-part design are unavailable.

## Tests

Use the development stack with a PostgreSQL role allowed to create a disposable
test database. The commands below run from the repository root.

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test
node --test oligostore/static/js/cloning_assembly_state.test.js oligostore/static/js/record_map_layout.test.js oligostore/static/js/record_window_report.test.js
```

Default discovery includes the original three `*_tests.py` modules and new
`test_*.py` modules. Six integration tests require private files in
`media/sequence_files`. To include them locally, run
`docker compose exec -e OLIGOSTORE_TEST_LOCAL_MEDIA=1 web python manage.py test`.
CI uses Python 3.11, PostgreSQL 15 and Node 24. Rebuild the development image
after changing the pinned direct dependencies.

### Backup and restore rehearsal and browser tests

Run the dedicated operations suite from the repository root with Docker
Compose. The first build installs PostgreSQL 15 tools, Chromium, ChromeDriver,
WebKitGTK, Xvfb and Selenium, and compiles the browser styles from the lockfile.

```bash
docker compose -f docker-compose.operations.yml up --build --abort-on-container-exit --exit-code-from checks --attach checks
docker compose -f docker-compose.operations.yml down
```

The first command returns the test exit code. Run the second for cleanup
even after a failure. The separate `oligostore-operations` project has an
internal network, no published ports and no development data mounts. Its
PostgreSQL and Redis data live in memory. All fixtures, uploads and backups
are temporary. A second Python process verifies a shared viewer read with
parsing disabled. Normal Django discovery excludes these integration modules.

The rehearsal takes a custom-format PostgreSQL dump and a ZIP of synthetic
media while writers are idle. It changes the synthetic originals, then
restores the pair into a fresh database and directory. It compares all
media paths and SHA-256 hashes, runs migration and archive checks, and
verifies shared and denied reads, export bytes, historical data, pending
cleanup, search index refresh, submission IDs and the next generated user ID. The test only
unpacks the ZIP it just created. It does not create an operational backup
or verify a deployment's storage, roles or recovery time.

The Chromium and WebKitGTK tests use Django's live test server, authenticated test
sessions, real form submissions and the application's JavaScript. They
exercise stale previews, edits and reversions, recovery after HTTP 503,
revoked permissions, keyboard navigation, rotation, origin-spanning drag
selection, PNG generation, synchronized record selection,
annotation changes, project navigation and historical review. Synthetic preview responses
keep the browser checks independent of domain calculations. Chromium runs
with its sandbox disabled inside the isolated, non-root test container.
Keep this stack isolated from external sites and private data.

## How to Use oligostore

After starting the stack and logging in:

1. Create or import primers from `Primer List`.
2. Create primer pairs from existing primers.
3. Create a project from `Projects`.
4. Attach primer pairs and sequence files on the project dashboard.
5. Run sequence analysis or primer-binding analysis.
6. Download selected primers, primer pairs, or project sequence files.

## Local HTTPS Setup (OpenSSL + Docker + NGINX + Django)

Use this for production-like local HTTPS.

### Architecture

```text
Browser
  -> HTTPS (443)
  -> NGINX (TLS termination)
  -> HTTP (8000)
  -> Gunicorn
  -> Django
```

- TLS is terminated by NGINX.
- Django and Gunicorn run behind NGINX over internal HTTP.

### 1. Generate a self-signed certificate

From the project root:

```bash
mkdir -p nginx/certs
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout nginx/certs/localhost.key \
  -out nginx/certs/localhost.crt \
  -subj "/CN=localhost"
```

Expected files:

```text
nginx/certs/localhost.crt
nginx/certs/localhost.key
```

### 2. Prepare production env files

`docker-compose-production.yml` uses `.env.production` (and currently `.env` for `worker`), so ensure both files exist with required Django/PostgreSQL values.

At minimum in `.env.production`:

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost
POSTGRES_DB=oligostore
POSTGRES_USER=oligostore
POSTGRES_PASSWORD=oligostore
POSTGRES_HOST=db
POSTGRES_PORT=5432
```

### 3. Start the production stack

```bash
docker compose -f docker-compose-production.yml up --build
```

### 4. Verify HTTPS

```bash
openssl s_client -connect localhost:443 -servername localhost
curl -vk https://localhost
```

### 5. Trust certificate on Windows (optional)

Export and import the certificate into your trusted root store:

```bash
openssl x509 -in nginx/certs/localhost.crt -out localhost.crt
```

If the certificate is not trusted, browser warnings are expected for self-signed certificates.

# TODO's
