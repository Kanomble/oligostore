# Oligostore laboratory workspace

## Opening a record

Sign in and open **Sequence files → Open record**. The selector numbers
records in file order, starting at 1. This allows two records with the same
identifier to be inspected separately. For more than 200 records, enter
a number or an exact unique identifier. The sidebar lists the first six
accessible projects and the six most recently opened workspace items. The
Projects page lists the rest. Use the menu button to collapse navigation.

Press `/` to focus global search. Results group names, descriptions and
stored references by collection. The second section searches sequence
identifiers, imported labels and current local annotations inside uploads.
The file search checks accessible uploads from newest to oldest and shows
20 matches per page. **Next matches** continues across file boundaries.
Unreadable uploads are counted separately.

### Map, sequence and annotations

Circular records open on **Map** by default. The center identifies the
record, length and topology. The flag marks position 1 and the direction
of increasing coordinates. The two screenshots show the same synthetic
record with the same reverse-strand annotation selected.

| Previous viewer | Updated viewer |
| --- | --- |
| [![Original circular map](screenshots/map-before.png)](screenshots/map-before.png) | [![Updated circular map](screenshots/map-after.png)](screenshots/map-after.png) |

Select an annotation in the table, click its arrow or label, or focus its
map segment and press Enter or Space. The inspector, map and nucleotide
highlight share the selection. Hover an arrow for its full label and
positions. Use **Layers** and the annotation filters to reduce clutter.

Drag clockwise along the ring to select an interval. The highlight follows
the pointer. Crossing the flag selects the end and beginning of the record.
For exact coordinates enter Start and End and choose **Go**. **View sequence**
opens the selected start. **Continue at 1** moves to the second portion of
a wrapped selection. Drag over nucleotide text to update the inspector.
**Collapse** hides the nucleotide rows while keeping the map visible.

Use **+** and **−** to zoom, arrows to pan, and **Fit** to see the entire
record. A dashed arc indicates the linear detail window under the circle.
For dense paged data, the map reports when its annotations are limited
to that window. Use the rotation buttons to turn the display by 15 degrees.
Click the degree value to reset orientation. Coordinates stay fixed.
**Focus** expands the workspace within the browser. Escape exits focus.
**PNG** saves a local image of the main plot, including its current
selection, rotation and visible labels. It excludes the separate detail
strip, inspector and nucleotide text. Treat images with record names and
annotation labels as private data.

The viewer stores the record number, tab, selected region or feature,
viewport, rotation, table filters and visible categories in the URL. Tab changes
support browser Back and Forward. A link does not confer access. The
server checks every file, region request and write independently.

| View | What it shows |
| --- | --- |
| Overview | Metadata, topology, record length, map and annotation inventory |
| Map | Strand arrows, category switches and the selected region |
| Sequence | Up to 600 bases at a time, grouped into text runs |
| Annotations | Filter by label, type, notes or origin and sort by position, label, type or strand |
| Primers | Stored primer features and accessible saved binding results |
| Restrictions | Existing window-based viewer output, requested only on this tab |
| History | Import metadata, current checksum and up to 50 recorded changes for this identifier |

Unknown topology uses a labeled linear display. Only a record explicitly
marked circular can have a local annotation crossing the origin. A missing
or undefined sequence disables editing. Duplicate, missing and overlong
identifiers disable both local feature attribution and editing.

### Annotation permissions and coordinates

The file uploader can create local custom annotations and edit or delete
their own custom annotations. Shared readers can see descriptions, notes
and change history. Imported, primer-linked and saved analysis features
are read-only in this editor. Uploaded files remain unchanged.

Stored `SequenceFeature` positions and user inputs are **one-based and
inclusive**. A single position has equal start and end. Strand is stored
separately as +1 or −1. Reverse strand never implies swapped coordinates.
For a circular record of length N, start greater than end means the union
of [start, N] and [1, end]. Overlaps are allowed. The viewer converts
Biopython locations [a, b) to [a + 1, b] for each part, preserving part
strand. It skips unresolved or remote locations. The archive comparison
labels its raw parser locations separately.

The editor validates the file, record number, identifier, content revision,
feature owner and version in a transaction. The parser reads the same
bytes used to compute the SHA-256 digest. The revision also binds the
file ID, format and record number. Stale requests return HTTP 409.
After a file replacement, mismatched local features stay in the database
and are hidden on the replacement. Older features have no original
revision to check. Their first workspace edit binds them to the current
file. Deletion requires explicit confirmation.

Workspace edits form a display layer. Revision-bound features stay out of
the legacy analytical viewers and product and construct exports, including
an older custom feature once edited here. The original source and existing
archives remain intact. The workspace does not perform new primer design,
assembly calculations or feature projection. Legacy workflows remain
available through their original pages.

## Projects and history

Project members can add or remove records they can independently access.
Membership does not change ownership, sharing or the underlying record.
Primers from accessible linked pairs are marked **Via pair** unless
directly linked. Removing a direct link can leave this indirect relationship
visible. Adding a pair never grants access to its primers. Project ZIP
downloads contain only currently accessible files.

**History** verifies archives on the current page and shows recent imports,
annotation events and membership events. A verified archive has passed the
existing consistency checks. This status does not establish scientific
accuracy. Historical records without an archive cannot be compared as
snapshots. A damaged archive never falls back to current source files.
The comparison reports stored metadata, checksums and differences in
feature type, location and qualifiers. It counts duplicate features and
does not infer ancestry or claim that two features are the same revision.

The graph shows one hop of current database relationships. Select a node
to continue. Each group shows up to 50 accessible nodes. Current links
are separate from historical snapshots. Activity starts when the new
endpoints are deployed. Events are appended in the same transaction as
the change. Their lifetime follows the owning file or project. The log
does not reconstruct earlier activity or track direct database edits.

## Architecture and upgrade

The repository assessment found an existing Django app with independent
record permissions, a shared Biopython parser, linear and circular analysis
pages, project relations and a verified archive reader. The workspace
extends those services and uses Django templates, the existing Tailwind
build, scoped CSS, JavaScript and SVG. No separate frontend runtime or
second record store is required.

| Component | Responsibility |
| --- | --- |
| `core/services/workspace.py`, `core/templatetags/workspace_tags.py` | Collection permissions, record links, recent items and sidebar |
| `core/views/workspace.py`, `core/services/workspace_search.py`, `core/services/provenance.py` | Overview, directory, history, file search and related nodes |
| `core/views/workspace_files.py`, `core/services/workspace_annotations.py` | Source revision, bounded reads, validation and change events |
| `core/services/workspace_index.py`, `core/services/workspace_cache.py` | Temporary window storage, worker-local eviction and signed shared entries |
| `core/services/workspace_catalog.py`, `core/management/commands/index_workspace.py` | Persistent imported metadata and incremental rebuilding |
| `core/views/projects.py`, `core/services/project_inventory.py` | Inventory, access checks, project mutations and downloads |
| `core/services/revision_comparison.py` | Differences between verified stored records |
| `core/templates/core/workspace/`, `static/js/record_viewer.js`, `static/css/` | Shared workspace, inspector and interactive viewer |
| `static/js/record_map_layout.js`, `static/js/record_map.js` | Circular geometry, track assignment, label spacing and SVG interaction |
| `static/js/record_sequence.js`, `static/js/record_map_export.js` | Cancellable sequence windows and local PNG export |

The map update requires no schema migration. Deploy the scripts, templates
and styles together. The viewer controller owns the active tab, interval,
rotation, viewport and filters. It passes a snapshot to both map renderers.
Sequence requests carry the selected record number and revision. The
window reader aborts older requests and discards late responses.

The renderer converts an inclusive interval from start through end to
edges at start minus one and end. It packs an annotation's parts together,
checks overlap across the origin, and joins contiguous origin halves with
matching direction for display. It reserves track space for the selection
first. Wide arcs can carry curved text. Other labels use spaced slots on
each side, with full text available on hover. The circular view limits
overlap to six tracks on desktop and four on narrow displays, with a
400-segment drawing budget. Use the table to inspect omitted features.

Migration `0011_workspace` adds direct project links to primers and
constructs, category, color, description, notes, revision and version on
features, and a scoped event table. It adds no fabricated audit events.
Back up the matching database and media, review the migration plan and
apply pending migrations as described in the [README](../README.md).
Deploy the updated templates and static assets together.

Existing named project modification URLs now require **POST and a valid
CSRF token**. GET returns 405. Integrations that previously followed
mutation links must submit forms instead.

## Large files and search

The viewer consumes one parsed record at a time. Text imports are hashed
as the parser reads them. SnapGene imports use a seekable snapshot.
The initial load still reads the upload and can require memory proportional
to the largest individual record. The full import report independently
parses all records to retain original qualifiers and parser diagnostics.

### Persistent search

Migration `0012_workspace_search` enables PostgreSQL `pg_trgm`, adds a
per-upload index and stores record headers and imported feature labels
and descriptions. A GIN trigram index supports substring matches. Short
terms may still require scans. The database role must be able to enable
the extension or an administrator can enable it before migration. Rolling
back the migration leaves the extension in place for other consumers.

Run `python manage.py index_workspace` in the application container after
migration or a restore. Run it again to index changes. Use `--id 42` to
limit it to one upload or `--force` to reparse. Unreadable uploads are
reported by ID and cause a nonzero exit after the remaining files have
been checked. Search also builds missing or stale entries on demand.
A transaction locks the source row and replaces its entries in batches
of 500. Concurrent builders recheck the committed index after waiting.
A failed rebuild rolls back and the search skips the unavailable source.

Search checks visible files in descending ID order. It checks up to 512
warm file identities per batch and stops after finding one extra match.
PostgreSQL rechecks grants when fetching results. It joins local labels,
notes and descriptions to unambiguous record headers at query time,
including legacy features with blank revisions and features tied to the
current revision. The index contains imported metadata and checksums.
Treat it as private application data. Deleting the upload removes its
index. An index is replaceable and cannot establish historical provenance.

Even a warm search can require filesystem metadata checks for all
accessible uploads. Deep pages revisit preceding batches. A cold search
with few matches may need to parse the entire visible library, so prepare
large installations with the command before opening them to users.

### Viewer caches

Each worker retains up to 96 recently used uploads, 512 MiB of bases and
32 MiB of estimated metadata. Base strings above 64 KiB spill to private
temporary storage. Eviction releases the cache reference while active
readers keep their window. Search-only parses retain no bases and their
temporary metadata is released after indexing.

Compose configures a dedicated Redis service via `WORKSPACE_CACHE_URL`.
It has no published port, disables persistence, and uses a 256 MiB
all-keys LRU budget. Keep it private and separate from the task broker.
Viewer entries contain raw bases and imported metadata, signed against
the source key. The signature checks integrity and does not encrypt data.
Entries expire after 15 minutes. A change of source identity makes the old
entry unreachable immediately. An old entry can remain in Redis until
eviction or expiry. Each entry is limited to 32 MiB including up to 4 MiB
of metadata. Larger uploads use the local path. These retention budgets
do not bound peak request memory or temporary disk use.

Workers must share the same source files, stable filesystem identities,
database settings, media root and Django secret for cache reuse. Outside
Compose an empty URL disables shared caching. Missing, invalid or
unreachable cache entries fall back to the source. Simultaneous cold
viewer requests can parse the same file independently.

Permissions are checked before opening a file. On POSIX, the viewer and
catalog check device, inode, size and nanosecond modification and change
times. Where these are unreliable, they check a full digest and the
viewer skips Redis. Annotation writes always check the complete digest.
Neither viewer cache retains grants or local annotations. When changing
parser behavior or the stored projection, bump the relevant version in
`workspace_catalog.py` or `workspace_cache.py` and restart workers.

The browser displays 600 bases at a time and reuses the most recent
4,096-base sequence window. Restriction results stay scoped to the visible
window. Above 200 annotations or 65,536 characters of annotation notes and
descriptions, the server sends 30 table rows and up to 150 compact map
entries for the viewport. The inspector can load a selected item outside
that page. Filtering still examines the selected record's annotations on
the server. The default map uses the table's coordinate order and retains
at most 150 visible rows. A matching selected row outside that limit
replaces the last map entry. Local rows stream in batches of 256.

## Verification and limits

Local verification on 24 December 2026 passed all 284 tests across the
three suites. The clean-image Django run repeats the application tests.

| Check | Result |
| --- | --- |
| Django with local media and shared caching enabled | 249 passed |
| JavaScript | 15 passed |
| Isolated PostgreSQL and media recovery | 1 passed |
| Redis reuse across independent Python processes | 1 passed |
| Live Chromium | 11 passed |
| Live WebKitGTK | 7 passed |
| Clean-image Django | 243 passed, 6 local-media tests skipped |
| System check, migration drift and unapplied migrations | Clean |
| Read-only development archive check | 1 verified, 0 damaged |

Migration 0012 was applied locally after reviewing its plan. The first
index build processed 12 uploads. A repeat skipped all 12. The development
database was preserved. No hosted deployment was performed.

The [development and operations commands](../README.md#backup-and-restore-rehearsal-and-browser-tests)
cover the Django suite, JavaScript checks, a PostgreSQL and media recovery
rehearsal and live Chromium and WebKitGTK tests. Synthetic fixtures cover multi-record
files, circular compound locations, permissions, stale edits, relationship
visibility, search, archive corruption and migration from 0010.

The [map fixture](../oligostore/core/tests/workspace_map_fixture.py) contains
6,400 unknown bases and 16 display annotations. Both browser engines
checked rotation, dragging through the origin, the two highlighted sequence
regions, keyboard navigation, label separation, focus mode and PNG output.
The [geometry tests](../oligostore/static/js/record_map_layout.test.js)
exercise short and full-circle arrows, sparse and dense labels, seam
overlaps, strand direction and round trips between positions and angles.
These checks cover viewing existing records. No new restriction analysis,
primer design or PCR prediction workflow is included.

The [performance tests](../oligostore/core/tests/test_workspace_performance.py)
verified one parse for a 2 MB upload, three range requests, a record switch
and a search in one worker. After clearing worker memory, the
[persistence tests](../oligostore/core/tests/test_workspace_persistence.py)
searched 25 prepared uploads in two SQL queries without opening the files.
Both browser engines verified that two adjacent pages outside the initial
sequence block used one range request.

Median time in milliseconds to read the first 600 bases in the development
container over five trials with synthetic FASTA files, excluding HTTP,
permission queries and rendering, was as follows.

| 16 million bases | Parse without Redis | Parse and publish | Redis hit with empty worker | Warm worker |
| --- | ---: | ---: | ---: | ---: |
| Single line | 52.72 | 85.08 | 53.13 | 0.017 |
| 80 bases per line | 76.06 | 95.27 | 54.52 | 0.100 |

Redis avoids parsing on another worker but transfers the entire entry.
Publishing adds work on a miss. For simple single-line files a shared read
can cost as much as parsing the file. Performance depends on record
structure, storage, network latency and how frequently workers reuse files.

Restriction results remain limited to the displayed linear window. Missing
sites or empty results are not evidence of absence. WebKitGTK coverage
does not establish Safari compatibility. Hosted CI and a production
upgrade require separate verification.
