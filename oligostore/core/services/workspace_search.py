"""Search visible catalog generations, preserving viewer order and live local edits."""
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import F, Q, Value

from ..models import WorkspaceSearchEntry
from .file_review import ImportUnavailable
from .workspace import link, records
from .workspace_catalog import current_catalog, refresh_catalog, source_stamp


@dataclass
class SearchResult:
    rows: list
    page: int
    scanned: int = 0
    failed: int = 0
    more: bool = False


def _matches(user, generations, term):
    # Recheck access in SQL when fetching hits. An old generation cannot be
    # matched after a concurrent rebuild, even if the source ID is unchanged.
    entries = WorkspaceSearchEntry.objects.filter(
        catalog_id__in=generations, catalog__source__in=records(user, "file"),
        catalog__file_name=F("catalog__source__file"), catalog__file_type=F("catalog__source__file_type"),
    )
    fields = dict(source_pk=F("catalog__source_id"), file_name=F("catalog__source__name"),
                  record_number=F("number"), identifier=F("record_id"))
    imported = entries.filter(search_text__contains=term.casefold()).values(
        **fields, section=Value(0), position=F("ordinal"), display=F("label"),
    )
    # Only unique record headers have a local_revision. Bind all predicates
    # to one joined feature, including its current revision and text.
    local = entries.filter(ordinal=-1).exclude(local_revision="").alias(
        feature_record=F("catalog__source__user_features__record_id"),
        feature_revision=F("catalog__source__user_features__source_revision"),
        feature_label=F("catalog__source__user_features__label"),
        feature_description=F("catalog__source__user_features__description"),
        feature_notes=F("catalog__source__user_features__notes"),
    ).filter(
        Q(feature_revision="") | Q(feature_revision=F("local_revision")),
        Q(feature_label__icontains=term) | Q(feature_description__icontains=term) | Q(feature_notes__icontains=term),
        feature_record=F("record_id"),
    ).values(**fields, section=Value(1), position=F("catalog__source__user_features__pk"),
             display=F("feature_label"))
    return imported.union(local, all=True).order_by("-source_pk", "record_number", "section", "position")


def _hit(row):
    params = {"record": row["record_number"]}
    if row["position"] != -1:
        prefix = "f" if row["section"] else "i"
        params.update(tab="annotations", feature=prefix + str(row["position"]))
    return {"url": link("file", row["source_pk"]) + "?" + urlencode(params),
            "file": row["file_name"], "identifier": row["identifier"], "text": row["display"]}


def _generations(user, report):
    sources = records(user, "file").select_related("workspace_index").order_by("-pk")
    ready = []
    for source in sources.iterator(chunk_size=512):
        try:
            catalog = current_catalog(source, source_stamp(source))
            if not catalog:
                if ready:
                    yield ready
                    ready = []
                catalog, _ = refresh_catalog(source.pk)
                # Search new material before paying to parse another cold file.
                report.scanned += 1
                yield [catalog.pk]
                continue
        except ImportUnavailable:
            report.failed += 1
            report.scanned += 1
            continue
        report.scanned += 1
        ready.append(catalog.pk)
        if len(ready) == 512:
            yield ready
            ready = []
    if ready:
        yield ready


def search_uploads(user, term, page=1, size=20):
    report = SearchResult([], page)
    skip = (page - 1) * size
    if skip > 2**63 - 1:
        return report
    for generations in _generations(user, report):
        matches = _matches(user, generations, term)
        remaining = size - len(report.rows)
        rows = list(matches[skip:skip + remaining + 1])
        if skip and not rows:
            skip = max(0, skip - matches.count())
            continue
        skip = 0
        report.rows.extend(_hit(row) for row in rows[:remaining])
        if len(rows) > remaining:
            report.more = True
            break
    return report
