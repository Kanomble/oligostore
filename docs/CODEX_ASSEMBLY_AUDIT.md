# Codex audit: restriction-ligation and Golden Gate assembly

**Repository:** [Kanomble/oligostore](https://github.com/Kanomble/oligostore)  
**Baseline:** [`main @ da860a263aaf7a6f7f7760b27cb9bf32bd832bd4`](https://github.com/Kanomble/oligostore/commit/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4) — “refactored cloning strategy”, 9 July 2026  
**Audit date:** 23 December 2026  
**Scope:** in-silico assembly correctness, reproducibility, input validation, user workflow, persistence, exports and regression testing. This is a software audit and implementation brief, not an experimental protocol.  
**Status:** read-only source audit of the baseline; no application code changed. Findings below are code-confirmed unless marked **verify**; backend execution is outstanding.

### Local verification on 23 December 2026

At `38d6e3d` only this brief differed from the audited commit. Git tracked
only the migration package marker, but the development checkout contained
ignored schema migrations 0001 through 0005. The local drift check passed
with those files present. Phase A tracks that history without creating a new
schema or changing the development database.

The development container reported Python 3.11.15, Django 5.0 and Biopython
1.87. The default command found zero cases. Explicit modules ran 162 with
three pre-existing failures. The Node suite passed 7/7. The failing tests were
`test_primer_delete_permission` (404 versus 403),
`test_analyze_primerpair_products_allows_wraparound_product_on_circular_record`
(0 versus 1) and `test_binding_services_use_sequence_file_loader_helper`
(4 versus 1). In addition to the two
template files, three service tests read private FASTA, GenBank or SnapGene
files. Six tests total now require the explicit local media option in README.

The primer follow-up resolved all three failures. The delete test now checks
the owner-only lookup's 404 response and verifies the row survives. The loader
mock returns a fresh iterator per call and checks the default scan results.
Circular slicing now preserves a full turn at equal boundaries. Local verification
passed all 173 Django cases with media enabled and all eight Node cases.
Default Django discovery passed 167 cases and skipped the six media cases.

### Implementation follow-up by finding

See the [follow-up scope audit](SOFTWARE_SCOPE_AUDIT.md) for prioritized
data protection, interoperability and testing work at `0f66e46`.

The original findings and acceptance criteria below describe the audited
baseline. This table records changes on `codex/assembly-audit` in execution
order. A partial entry leaves the remaining acceptance criteria open.

| Phase and finding | Work verified locally | Remaining scope |
| --- | --- | --- |
| A · P2-10 | Tracked migrations 0001–0005, direct dependency pins, default discovery and CI workflow. Six private-media cases are opt-in. | Hosted CI and a real existing-install upgrade remain unverified. |
| B · P0-01 | The unsupported full-insert path returns a typed error and no product. The form rejects conflicting values. Invalid previews have no save action. Saved pages distinguish archived, historical and unverified records. Historical pages warn that annotations may change with current sources. | Other incomplete evidence and ambiguous candidates remain in P0-03 and P0-05. |
| C · P0-02 | Map overlays are separate from submitted state. The wizard reports backend failures as HTTP 503 with `search_unavailable` and discards partial results. A successful empty search stays distinct. | Canonical topology and cut coordinates, origin handling and closure checks remain open. |
| C · P0-03 | Input guards reject empty or malformed data. | End representation, orientation and compatibility invariants remain open. |
| C · P0-04 | Form choices use server-generated IDs bound to user, sources, role, pair and existing choice labels. Raw, stale and foreign choices fail. Map clicks inspect overlays only. | The existing server still offers explicit fragment options only for its previously supported mode. No multi-enzyme fragment engine or map-to-plan selection was added. |
| C · P0-05 | Explicit form fields prevent overlay changes from silently editing the plan. | The underlying candidate search, implicit alternatives and orientation selection are unchanged. |
| D · P0-06 | Archived exports preserve the original annotation output. | Reverse, clipped and wrapped feature projection remain uncorrected. Reproducibility does not establish feature accuracy. |
| D · P1-07 | The display snapshot includes a versioned review with source identities, checksums, topology, choices and result metadata. Migrations 0009 and 0010 added a unique submission ID and an independent archive version. | Two source roles remain. No general ordered multi-part schema. |
| D · P1-08 | Detail, linear view, download, file save, comparison and the maintenance command share archive checks. Version 2 also checksums display metadata and the review. Version 1 remains readable. Linked sources are protected from deletion. A failed file access grant rolls back the row and removes only the newly written file. | Preview preparation still invokes existing validation and export code. Pre-archive exports depend on current sources. Version 1 cannot detect every change to well-formed metadata. |
| E · P1-09 | Unsupported strategies fail visibly at all three POST steps, with no default strategy fallback. | No Golden Gate design engine or workflow. The tested shared-engine prerequisite is unmet. |
| F · P2-10 | Keyboard inspection, labeled controls, immediate stale state, bounded map display, duplicate-record rejection and configured template allowlist. Saved-record queries and display serialization now have separate modules. CI includes a recovery rehearsal and four Chromium tests. | Full candidate limits, broad performance profiling, exhaustive browser coverage and the remaining module split are open. |

### Saved-record follow-up on 24 December 2026

Archive list labels, detail labels and search use names saved at review time.
Sharing the archive does not reveal later source renames. Opening a record
without an archive requires access to every linked file, product and product
parent. When access is missing, the list hides source names and actions
that need those sources. The owner can still delete the record.

The [regressions](../oligostore/core/tests/test_assembly.py) cover revoked
and restored access, private renames, historical labels and malformed
display or source metadata. The archive checker rejects malformed display
sections even when a version 2 checksum matches. List badges indicate
stored archive evidence. Opening the record performs the full check.

All 218 Django tests passed locally with private media, along with eight
JavaScript tests, the recovery rehearsal and four Chromium tests. System
and migration checks passed. The read-only local archive check found one
verified record and zero damaged records.

### Earlier browser and performance checks

Browser smoke checks used an isolated rendered test response with form submission
disabled. The IDE Browser verified overlay changes, Space on a marker, stale
state after a topology edit, restoration on reverting, and disabled dependent
fields after changing the plan. Django client tests exercised the actual POSTs.
The README lists the commands and display limits.

The inventory regression counted six full asset menu builds across two
preview requests before the change, and zero afterward. Both requests still
check the selected sources, including when a user loses access.

The two-source preview regression measured 17 backend search calls before
request-scoped reuse and two after it. Another request performs fresh calls.
The list fetches archive presence and version flags without loading the complete
snapshot or sequence. The linear view parses a stored record once.

## 1. Executive assessment

Oligostore is beyond a prototype for simple cloning: it has a Django asset inventory, primer/PCR-product workflows, construct persistence, a two-step assembly designer, digest maps, a local JS selection model, server-side preview/validation, and GenBank export with feature projection. Recent commits concentrate on the cloning strategy and restriction display. The assembly module is nonetheless a **partially implemented two-input restriction-ligation simulator**, not yet a general restriction assembly engine or a dedicated Golden Gate designer.

The next development milestone should be **trustworthy, reproducible digital assembly before additional UI complexity**. In particular, do not implement Golden Gate by relabeling the existing same-enzyme route: its assumptions, stored representation and validation semantics are insufficient. Share a digest/result model between strategies, but keep their policies distinct.

| Capability | Baseline stage | Target |
| --- | --- | --- |
| Asset selection | Established: sequence-file record, template, PCR product | Retain selectors, explicit source topology and provenance; support multiple part instances |
| Enzyme/site display | Interactive maps/table, linear and circular drawing | One canonical topology-aware server-side representation |
| Restriction assembly | Single- and two-enzyme special cases, generated-end checks in most cases | Explicit digest plan, selectable actual fragments, orientation and unambiguous product validation |
| Golden Gate | Type IIS end handling in restriction tests; no strategy in model | Explicit strategy and multi-part design workflow, with graph/selection and structured validation |
| Product preview | Sequence, length, validity, cut summaries | Chosen fragments, orientation, joins, diagnostics, alternatives and reproducible result |
| Persistence/export | One vector and insert, snapshot of display; sequence and feature export | Versioned immutable assembly plan/result, orientation-aware mapping and consistent exports |
| Verification | Substantial Django test code; JS state suite passes | Discoverable deterministic tests and CI; integration and coordinate/orientation regressions |

### Repository health / evidence

- The connector returned only `main` at the audited SHA, zero open issues or pull requests and zero Actions workflow runs at inspection time. The tree contained no `.github/workflows/`.
- Dependencies: Django 5.0, Celery, Redis, Biopython, pydna, primer3-py, PostgreSQL, Tailwind/DaisyUI. Biopython is not pinned in `oligostore/requirements.txt`; restrict version drift before changing coordinate-sensitive behavior.
- `core/services/cloning.py` is approximately 3,164 lines and owns asset loading, search, validation, coordinate/digest logic, visualizations and persistence. Separate these concerns by behavior, not by a broad rewrite.
- The existing backend test files are `core/tests/services_tests.py`, `views_tests.py` and `models_tests.py`. They are named `*_tests.py`, unlike the default `test*.py` discovery pattern. Treat discovery as a gate, not evidence that these tests currently run.
- I ran the exact three assembly JS files retrieved from the audited commit using Node v24.24.0: `node --test cloning_assembly_state.test.js` — **7 passed, 0 failed**. Two tests are source-text checks, not DOM/browser integration tests.
- Django/Biopython and the other backend dependencies were not installed in the audit environment. The Django suite, browser UI, database migrations, or real end-to-end sequence export were not executed here. Do not treat static findings as runtime reproductions.
- `core/migrations/` contains only `__init__.py` at baseline; README's startup TODO already calls out migration handling. Confirm a fresh install and existing DB upgrade path before adding model fields.

## 2. Current implementation and ownership map

| Area | Entry points / evidence |
| --- | --- |
| Data model | `CloningConstruct` has one vector/source and one insert/source, indexes, strategy, two enzyme names, result, topology, validity and detail snapshot. [models.py:389–463](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/models.py#L389-L463) |
| Source resolution | `ResolvedCloningAsset` and `resolve_asset_choice` enforce record resolution; use access-filtered assets. [cloning.py:18–64](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L18-L64), [cloning.py:1850–2013](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L1850-L2013) |
| Digest library | `RestrictionEnd`, `DigestedFragment`, `RestrictionCutEvent`, compatibility helpers and strategy dispatcher. [cloning.py:1629–1847](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L1629-L1847), [cloning.py:2015–2332](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2015-L2332) |
| Current strategy cases | Explicit same-enzyme fragments, legacy one-/two-cut paths, two-enzyme generated-end and legacy paths. [cloning.py:2357–2810](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2357-L2810) |
| UI / controller | Forms resolve vector-only enzyme choices, hidden fields hold pair and fragment selections; view handles assets, preview and save. [forms.py:171–357](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/forms.py#L171-L357), [cloning.py:293–432](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/views/cloning.py#L293-L432), [cloning_construct_form.html:83–269](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/templates/core/cloning_construct_form.html#L83-L269) |
| Map payload / state | Server builds map and counts; browser renders digests from positions and holds local preview state. [cloning.py:1092–1293](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L1092-L1293), [cloning_assembly_state.js:30–159](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/static/js/cloning_assembly_state.js#L30-L159), [cloning_assembly_preview.js:279–333](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/static/js/cloning_assembly_preview.js#L279-L333) |
| Persistence and read model | `preview_cloning_construct`, detail snapshot construction and `save_cloning_construct`. [cloning.py:2813–2887](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2813-L2887), [cloning.py:2900–3132](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2900-L3132) |
| Export | `build_cloning_construct_record`, `_map_location_parts`, GenBank/sequence-file save. [cloning_exports.py:71–102](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning_exports.py#L71-L102), [cloning_exports.py:298–467](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning_exports.py#L298-L467) |

Existing strengths to preserve: explicit record selection for multi-record assets, access/ownership checks, source topology metadata, local editing without automatic POST on each click, server recomputation on save, rejecting invalid previews in the save service, transaction boundaries, export reproducibility check, and old detail snapshot compatibility. Do not regress primer/PCR workflows.

## 3. Prioritized findings

Severity: **P0** = incorrect product or unsupported result can be presented as valid; **P1** = functional/reproducibility gap; **P2** = maintenance/UX/operability. Every issue below needs a failing regression, a narrowly scoped fix, and verification of the full workflow.

### P0-01 — Unsupported two-enzyme join is reported as valid

**Evidence:** [cloning.py:2720–2750](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2720-L2750). If the selected enzymes have no insert events, the legacy fallback concatenates the entire insert between vector cut coordinates, returns `is_valid=True` and explicitly says no generated ends were checked. The UI presents validity and the view allows save ([cloning.py:371–398](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/views/cloning.py#L371-L398)). No distinction between a plausible product and an unverified hypothetical sequence.

**Required behavior:** make new restriction plans fail closed on missing/unknown junction evidence. Represent legacy compatibility mode explicitly and never label it “validated”. Block normal new saves of unresolved products; preserve historical reads/exports without silently changing old sequences. Change legacy fixtures deliberately, not by weakening the new rule. Empty/unparseable inputs and unsupported end kinds also must not produce “valid”.

**Acceptance:** a plan lacking verifiable end data has stable diagnostic codes and no validated result; explicit old-version records remain readable; a crafted save POST cannot bypass validation.

### P0-02 — Geometry and topology have multiple, inconsistent implementations

**Evidence:** enzyme detection, `_find_cut_positions` and `_restriction_search_positions_by_name` hard-code `linear=True` ([cloning.py:636–703](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L636-L703), [cloning.py:972–981](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L972-L981)); circular fragment generation subsequently wraps coordinates ([cloning.py:1744–1786](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L1744-L1786)). Validators receive circular flags but several paths never use them in the cut search; `preview_cloning_construct` independently sets output topology ([cloning.py:2813–2846](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2813-L2846)). Recognition count is a literal substring search ([cloning.py:666–677](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L666-L677), [cloning.py:922–958](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L922-L958)), different from cleavage detection. Exceptions in search become empty sites rather than explicit errors.

**Required behavior:** centralize a tested cut-event representation and use it in validation, previews, map payload, selection and exports. Carry topology as input, output topology as an explicit constraint, and coordinate units and boundaries in a documented contract. Distinguish no events, unsupported events and search failure. A circular coordinate at the origin must not disappear or be confused with a linear terminal boundary. Do not claim circular closure just because a checkbox was selected.

**Acceptance:** UI counts, persisted selection IDs and validator reference the same events; origin-wrapping synthetic fixtures and invalid/missing events have deterministic outcomes. Verify behavior for supported enzyme metadata against the installed pinned library, including reverse-strand recognition and origin crossing.

### P0-03 — Generated end and orientation representation needs stronger invariants

**Evidence:** `_restriction_end_from_cut` infers the second-coordinate and recognition start from one top coordinate and `fst5/fst3`, uses a plain slice, and does not store a recognition orientation or second-cut identity ([cloning.py:2052–2091](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2052-L2091)). `_reverse_restriction_end` changes the side but retains the same overhang string and coordinate fields ([cloning.py:2031–2041](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2031-L2041)). The compatibility function compares string/polarity/side; it does not explicitly reject empty sticky-end strings or incomplete metadata ([cloning.py:2094–2132](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2094-L2132)). Exact semantics for reverse transformations and enzymes with differing metadata are **verify**, not asserted experimental failures.

**Required behavior:** establish a documented end representation with explicit unknown/invalid state and consistent reference orientation. Implement transformation invariants and test canonical comparison independent of enzyme label. Unsupported enzyme metadata must be rejected explicitly rather than approximated. Test with small artificial fixtures and independent expected outcomes, not a second invocation of the same implementation.

**Acceptance:** equivalent forward/reversed representations agree, incorrect/unknown end data cannot be “compatible”, every displayed junction is the one actually validated. Include mixed end types, polarity mismatch, nonpalindromic abstract ends, terminal boundaries and malformed/ambiguous data in regression coverage.

### P0-04 — Fragment selection and the actual digest plan disagree

**Evidence:** `CloningConstructAssemblyForm` supplies fragment choices only for equal enzyme names ([forms.py:285–325](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/forms.py#L285-L325)); server rejects indexes when names differ ([cloning.py:2774–2809](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2774-L2809)). Browser renders selectable fragments for all overlay enzymes ([cloning_assembly_preview.js:279–333](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/static/js/cloning_assembly_preview.js#L279-L333), [cloning_assembly_preview.js:744–767](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/static/js/cloning_assembly_preview.js#L744-L767)). `setSelectedEnzymes` derives the pair from the first two selected entries ([cloning_assembly_state.js:61–72](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/static/js/cloning_assembly_state.js#L61-L72)), while map digests can include every selected enzyme. Server builds overlay maps separately from strategy validation ([cloning.py:1114–1205](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L1114-L1205)).

**Impact:** a displayed selectable multi-enzyme fragment may not correspond to a fragment accepted by the assembly backend. The same numeric index can represent different coordinates when overlays change. A map-only choice can alter the assembly enzyme pair.

**Required behavior:** distinguish **display overlays** from **reaction/digest selections**; never derive one implicitly from the other. Server returns authoritative fragment identities bound to input revision, digest plan and coordinates. UI may render locally but submits only meaningful IDs. Invalidate stale fragment IDs on plan or asset change; present an appropriate explanation rather than accepting a different fragment silently.

**Acceptance:** add/remove an overlay without changing the saved plan; choose an actual fragment supported by the selected restriction plan; stale/foreign IDs are rejected. Integration test through POST and map interaction. In a multi-enzyme plan, all map assemblies must derive from the same authoritative event set.

### P0-05 — Candidate selection can silently choose a different plan

**Evidence:** `_generated_insert_fragment_candidates` may scan all common enzymes when only one preferred cut event is found ([cloning.py:2195–2275](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2195-L2275)). Candidate pairs are slices between positions, not necessarily actual adjacent fragments of the explicitly chosen complete digest. `_select_compatible_insert_candidate` returns the first acceptable forward/reverse candidate ([cloning.py:2301–2330](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2301-L2330)). The two-enzyme route requires exactly one cut per named vector enzyme and doesn't support ambiguous vector fragments ([cloning.py:2608–2723](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2608-L2723)). Same-enzyme explicit mode validates only the forward candidate ([cloning.py:2386–2415](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2386-L2415)).

**Required behavior:** candidates must be derived solely from an explicitly scoped plan and actual retained fragments; alternatives must not be silently selected or use unrequested enzymes. Expose ambiguous and unsupported states with an explicit user choice; persist the selected orientation and plan instead of relying on iteration order. Make legacy auto-selection isolated and versioned.

**Acceptance:** fixture with two possible products requires an explicit selection or an ambiguity status. Reordering source list does not implicitly swap the selected outcome. Synthetic fixtures for zero, one and several valid candidates; both orientation cases and explicit chosen fragment identities.

### P0-06 — Reverse assembly feature projection is not orientation-aware

**Evidence:** the reverse branch can construct `insert_candidate.reverse_sequence` but stores the same three-value source mapping as forward ([cloning.py:2688–2718](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2688-L2718)). `_map_location_parts` maps offsets monotonically forward and preserves feature strand ([cloning_exports.py:71–102](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning_exports.py#L71-L102)). The export can reproduce the sequence yet attach features at incorrect positions/orientations.

**Required behavior:** every product interval must have a source identity, source span, output span and orientation. Map source feature location/strand using that transformation; account for wraparound and clipped/compound features. Derive mapping from the authoritative chosen plan, not from inference in exporters.

**Acceptance:** artificial annotated assets with non-symmetric features are round-tripped through forward/reversed and circular cases; verify feature bounds, strand, part order, qualifiers, output length and exact saved sequence. Document handling of truncated features.

### P1-07 — One-vector/one-insert data schema prevents general assembly

**Evidence:** the single `restriction_ligation` choice and two asset fields in [models.py:389–454](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/models.py#L389-L454), strategy rejection in [cloning.py:2161–2181](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2161-L2181), two-step form and save path [cloning.py:330–398](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/views/cloning.py#L330-L398). There is no Golden Gate strategy, ordered part list, per-part fragment/orientation or general result junction model.

**Required behavior:** additive, versioned data model for an assembly plan with part instances, strategy-specific parameters, selections, and a persisted result. A repeated source must be representable as distinct instances. Keep legacy fields readable; do not overwrite existing assembled sequences or make new rows depend on mutable media. Source access must be checked for every part.

**Acceptance:** old records migrate/read unchanged, new restriction records can be represented in the same schema as ordered multi-part plans, and the persisted plan can be reviewed and exported consistently.

### P1-08 — Preview/save/detail/export use different paths and snapshots

**Evidence:** save reruns validation (good), but the detail builder revalidates directly through the restriction function ([cloning.py:2960–2999](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2960-L2999)); snapshot contains display only ([cloning.py:2900–2957](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L2900-L2957)). Export also resolves current asset contents and hard-codes `_validate_restriction_ligation`, requiring exact sequence reproduction ([cloning_exports.py:298–345](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning_exports.py#L298-L345)); changed inputs or new strategy logic can break old exports. Result topology and chosen orientation are not captured in a single authoritative result. The preview form renders a save button even for invalid previews ([cloning_construct_form.html:257–269](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/templates/core/cloning_construct_form.html#L257-L269)) although server prevents invalid saves.

**Required behavior:** preview returns one versioned result with all diagnostics, selected fragments, product/junction/provenance information and input revision. Persist sufficient information to reproduce or export the historical result. Detect stale input revision/preview fingerprints on save; do not trust hidden fields. Avoid re-running strategy-specific logic in detail/export; dispatch through one service or use saved results. Disable save visually and server-side when invalid/stale.

**Acceptance:** successful preview, save, detail, linear view, GenBank and saved sequence file agree on sequence, length, topology and annotations; changed source content between preview and save produces a stale-state message and asks for a fresh preview; historical export does not silently remap to different data.

### P1-09 — Golden Gate needs a distinct validation policy and design flow

**Evidence:** existing Type IIS helpers and tests ([services_tests.py:519–558](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/tests/services_tests.py#L519-L558), [services_tests.py:1062–1208](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/tests/services_tests.py#L1062-L1208)) exercise portions of the restriction path but are not an independent assembly workflow. Model strategy dispatch and view assume two input assets and two enzyme fields.

**Proposed scope:** expose a dedicated in-silico **Golden Gate** plan/preview, using the shared digest and result contract after P0 issues are solved. The interface should represent a selected backbone and ordered part instances, explicit intent and per-instance choices, junction/closure status, unresolved or ambiguous outcomes and warnings/errors. Validate the selected plan rather than attempting to infer a user's desired construct. Reject unsupported cases clearly. Preserve exact selected design and source provenance. Do not offer experimental recipes, automatic sequence redesign, biological performance predictions or claims of laboratory success.

**Acceptance:** on synthetic fixtures, the view distinguishes valid, ambiguous, unsupported and invalid plans; the data model round-trips the chosen design and allows viewing all junctions instead of just two. A Golden Gate plan uses its own policy and is not routed via a restriction fallback. Document simulator assumptions and supported/unsupported cases.

### P2-10 — Missing automation, discoverability, and performance guardrails

- Create backend and Node CI gates. Make tests discoverable or invoke explicit modules. Add migration checks and pin/test the dependency versions relied on by digest behavior.
- Enzyme searches currently repeat `CommOnly.search` across several helpers; use request-scoped caching or one computation per asset/plan, not persistent global mutable state. Bound inputs and candidate counts; return an explicit limit/unsupported status, not a false valid result.
- Move the 3,164-line service toward focused modules for asset access, digest/coordinates, strategy validation, result serialization, UI read models and export. Preserve public imports/adapters until callers migrate.
- Update README to document the software-only restriction and Golden Gate workflows, test commands, schema upgrade path, and available limitations. Verify fixture-backed templates; the two hard-coded template names are resolved from media, and the baseline tree does not contain those files ([cloning.py:525–633](https://github.com/Kanomble/oligostore/blob/da860a263aaf7a6f7f7760b27cb9bf32bd832bd4/oligostore/core/services/cloning.py#L525-L633)). They must not be prerequisites for CI.

## 4. Recommended design contract (proposed, not existing)

Names are illustrative; adapt to existing Django conventions. Prefer a small typed boundary and adapters over a new framework.

| Entity | Contract |
| --- | --- |
| AssemblyPlan | strategy key/version; ordered asset instances; selection IDs; source and intended result topology; explicit digest plan; source revision/fingerprint |
| AssetInstance | instance ID, authorized source ID + record ID, source topology, source revision; distinct even when asset repeats |
| DigestResult | source/plan ID, canonical events, fragment IDs, coordinate/provenance records, structured failure or unsupported state |
| AssemblyResult | state (valid, invalid, ambiguous, unsupported, stale), structured diagnostics, chosen plan, result sequence/length/topology, ordered parts/junction references, version and source-to-result map |
| Diagnostic | stable code, severity, message, asset/fragment/junction reference; display and test independently of prose |
| ResultSegment | part instance ID, source span, output span, orientation, and wrap/split data |

A planning model and result model must be separate. One validated immutable result must drive every downstream representation. Legacy adapters should be isolated, read historical data without alteration, and clearly identify unverified historical results. An input fingerprint is a stale-state guard, not an authorization token.

## 5. Codex execution plan

Implement in small reviewable commits; finish regression testing for each stage before advancing. Do not rewrite the entire app or introduce a new UI stack.

- [ ] **Phase A — establish baseline:** start from audited or newer main; read intervening changes and repo instructions. Set up isolated environment, verify dependency versions, discover all Django tests with explicit module paths, run existing JS tests, pin versions, add CI and minimal synthetic fixtures. Record existing failing tests separately. Document migration strategy; no database reset.
- [ ] **Phase B — stop false positives:** add regression for legacy full-insert path with missing generated-end evidence, reject unverified new saves, validate malformed data, represent unsupported/ambiguous separately, and remove misleading success UI. Isolate historical compatibility behavior. Add explicit backend POST tests.
- [ ] **Phase C — canonical digest and restriction plan:** consolidate the topology/coordinate and selection contracts; remove deduced alternative enzyme use; support explicit fragment IDs and orientation; remove first-match ambiguity; ensure all map rows and previews derive from the plan. Add multi-enzyme UI selection tests, no browser-generated fragment index accepted without server verification. Preserve ordinary single-enzyme and directional use cases.
- [ ] **Phase D — result and provenance:** version plan/results, migrate existing constructs safely, use authoritative result for details and export, make feature projection orientation-aware; make stale saves and missing access deterministic. Ensure successful exports are equivalent after app reload, and existing records are maintained.
- [ ] **Phase E — Golden Gate strategy:** implement explicit strategy and strategy-aware plan/view contracts, ordered part selection, distinct diagnostics and a result preview that can show more than two junctions. Only proceed on the tested shared engine. No silent fallback when a strategy is unsupported. Gate with synthetic service, form/view and persistence tests.
- [ ] **Phase F — polish:** consistent part/junction map, accessible keyboard and form controls, visible invalid/stale state, clear result topology, explicit confirmation of alternatives, docs and CI. Profile and bound search/render workload.

### UI acceptance flow

1. Choose strategy, authorized source assets and exact records; distinguish display overlays from assembly choices.
2. Select the topology and intended fragments/part order through stable IDs. Show digest data from the server with selection state and diagnostics.
3. Preview explicitly. Report chosen parts, orientation, supported/unsupported state, input revision, warnings and errors, and product/junction view; no implied lab success.
4. Save only a current valid preview, with server-side authorization and validation. If input changes, hide stale result and show “Run preview again”.
5. Reopen saved construct, inspect its immutable plan and result, export or save as a sequence file with consistent features.

## 6. Regression test matrix

Use small synthetic, non-functional sequences or mocked event/fragment records, expected results independent of the function under test. Avoid relying on locally installed template media or laboratory samples.

| Area | Required tests |
| --- | --- |
| Input/search | empty, unsupported/malformed asset, no sites vs search exception, unknown enzyme, repeated record name, multi-record explicit selection, unauthorized asset |
| Coordinates/topology | linear and circular origin boundary, topology-specific digest counts, roundtrip coordinates, fragment identities and orientation transformations; unsupported enzyme metadata explicit |
| Restriction | compatible/incompatible ends, missing evidence, one vs several candidate results, multiple fragments selectable, same-/different-enzyme UI consistency, ambiguous orientation, stale/foreign ID |
| Golden Gate | strategy routing, multi-part plan serialization, duplicate source instances, abstract junction/closure status, unresolved or ambiguous plan errors, unsupported cases, invalid save rejection |
| Persistence | legacy records unchanged, new results include version/provenance, changed source between preview/save, rollback on failure, access on every part |
| Export | exact saved sequence and topology, feature bounds and strands for reversed/wrapped/clipped/compound mappings, roundtrip with SeqIO, reproducibility after reopening |
| UI/JS | overlays independent from plan, fragment IDs stable, invalid/stale save disabled, dynamic selection update, keyboard navigation, POST tampering rejected; retain 7 baseline tests or intentional equivalents |
| Operations | migration consistency, clean setup, complete test discovery, deterministic dependency version and bounded input workload |

### Runbook for Codex after changes

From repository root, using the documented development Docker stack and appropriate test DB (never production):

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py test core.tests.services_tests core.tests.models_tests core.tests.views_tests
docker compose exec web python manage.py test
docker compose exec web python manage.py makemigrations --check --dry-run
cd oligostore
node --test static/js/cloning_assembly_state.test.js
```

These are suggested commands for the repo layout, not claims that they ran during this audit. Ensure the default test invocation actually discovers the renamed or configured tests. Report commands, case counts, failures and scoped limitations. Add a dedicated assembly test module with normal discovery naming as new work lands.

## 7. Definition of done and guardrails

- [ ] No mandatory junction/plan evidence missing from a result labeled valid.
- [ ] Preview, saved sequence, detail, source mapping and export agree exactly for the selected plan.
- [ ] No hidden strategy fallback; no unrequested enzyme or implicit choice among alternatives.
- [ ] Source topology, output topology and selection identities remain consistent end to end.
- [ ] Old construct data is preserved; migrations and export behavior are documented.
- [ ] A distinct Golden Gate strategy is available through the normal asset → plan → preview → save workflow, with ordered parts and meaningful diagnostics.
- [ ] Code-level and integration regressions pass; CI runs discovered backend and JS tests; README describes supported cases and limitations.
- [ ] New APIs retain access and ownership checks, bound computation and handle malformed input.
- [ ] No unrelated primer/PCR/project rewrites, no experimental protocol guidance, and no implication of biological success from in-silico validity.

## 8. Suggested initial Codex task

> Read this audit and verify it against the current branch. Work on Phase A and P0-01 first, with dedicated regression tests. Establish a reproducible test run before making changes. Preserve historical construct records, but make new previews fail closed when validation evidence is missing; block saving an unsupported plan via either UI or direct POST. Use a typed diagnostic rather than only wording. Keep the patch focused and report what tests ran, what is still unverified, and proposed next steps. Do not implement Golden Gate or make broad schema changes until the restriction validation baseline and its regression coverage are sound.

Then proceed through Phases C–F in order; if assumptions are incorrect at the current HEAD, update this audit with source evidence before implementing.

---

*Audit provenance: GitHub default branch metadata, recursive tree, file content at the pinned baseline, recent commit list, open issues/PRs and Actions runs. Line links refer to the baseline commit. Only the local Node state suite was executed; backend and interactive behavior remain to be verified. No biological performance or experimental suitability is asserted.*
