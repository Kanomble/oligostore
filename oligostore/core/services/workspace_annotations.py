"""Read-only import projections and revision-bound local annotations."""
from dataclasses import dataclass
from hashlib import sha256
import json

from django import forms

from ..access import accessible_primers
from ..models import PrimerBindingResult, SequenceFeature
from .file_review import ImportUnavailable, read_import
from .workspace import link
from .workspace_index import indexed_upload

CATEGORIES = ("Custom", "Gene", "CDS", "Promoter", "Terminator", "Region", "Repeat", "Note")
FIELDS = ("label", "category", "color", "start", "end", "strand", "description", "notes")
INLINE_FEATURES = 200
PAGE_SIZE = 30
MAP_LIMIT = 150


@dataclass(frozen=True)
class Selection:
    records: tuple
    number: int
    warnings: int
    checksum: str
    revision: str
    ambiguous: bool

    @property
    def record(self):
        return self.records[self.number - 1]

    @property
    def circular(self):
        return self.record.annotations.get("topology", "").lower() == "circular"

    @property
    def available(self):
        return bool(len(self.record.seq) and self.record.seq.defined)


def revision_for(source, checksum, number):
    return sha256(f"{source.pk}:{source.file_type}:{checksum}:{number}".encode()).hexdigest()


def select_record(source, number, *, identifier=None, report=False, verify_bytes=False):
    if report:
        # Import review needs all original qualifiers and parser diagnostics.
        records, warnings, checksum = read_import(source, with_revision=True)
        identifiers = None
    else:
        index = indexed_upload(source, verify_bytes=verify_bytes)
        records, warnings, checksum = index.records, index.warnings, index.checksum
        identifiers = index.identifiers
    if identifier is not None:
        matches = [i for i, record in enumerate(records, 1) if record.id == identifier]
        if len(matches) != 1:
            raise ImportUnavailable("The identifier does not resolve to one current record. Open by record number instead.")
        number = matches[0]
    number = int(number)
    if not 1 <= number <= len(records):
        raise ValueError("Invalid record.")
    identifier = records[number - 1].id
    count = identifiers[identifier] if identifiers is not None else sum(r.id == identifier for r in records)
    ambiguous = not identifier or identifier == "<unknown id>" or len(identifier) > 255 or count != 1
    revision = revision_for(source, checksum, number)
    return Selection(records, number, warnings, checksum, revision, ambiguous)


class AnnotationForm(forms.Form):
    label = forms.CharField(max_length=255)
    category = forms.ChoiceField(choices=[(v, v) for v in CATEGORIES])
    color = forms.RegexField(regex=r"^#[0-9a-fA-F]{6}$")
    start = forms.IntegerField(min_value=1)
    end = forms.IntegerField(min_value=1)
    strand = forms.TypedChoiceField(choices=SequenceFeature.STRAND_CHOICES, coerce=int)
    description = forms.CharField(required=False, max_length=4000)
    notes = forms.CharField(required=False, max_length=4000)

    def __init__(self, selection, *args, **kwargs):
        self.selection = selection
        super().__init__(*args, **kwargs)

    def clean(self):
        values = super().clean()
        if "start" in values and "end" in values:
            start, end = values["start"], values["end"]
            if max(start, end) > len(self.selection.record.seq):
                raise forms.ValidationError("Coordinates exceed the record length.")
            if start > end and not self.selection.circular:
                raise forms.ValidationError("Only confirmed circular records can span the origin.")
        return values


def snapshot(feature):
    return {key: getattr(feature, key) for key in FIELDS}


def needs_paging(rows):
    return len(rows) > INLINE_FEATURES or sum(
        len(row.get("notes", "")) + len(row.get("description", "")) for row in rows
    ) > 64 * 1024


def annotation_page(rows, params, length):
    """Keep long descriptions and notes off the map and outside the current page."""
    def number(field, default):
        try:
            return max(0, int(params.get(field, default)))
        except ValueError:
            return default

    try:
        hidden = json.loads(params.get("hide", "[]"))
    except ValueError:
        hidden = []
    hidden = {item for item in hidden if isinstance(item, str)} if isinstance(hidden, list) else set()
    term = params.get("q", "").casefold()
    origin = params.get("origin", "")
    sort = params.get("sort", "start")
    if sort not in ("label", "type", "strand", "start"):
        sort = "start"
    selected = None
    first, last = number("first", 1), number("last", length)
    categories = set()
    matches = []
    for row in rows:
        categories.add(row["type"])
        if row["key"] == params.get("feature"):
            selected = row
        if row["type"] in hidden or (params.get("tab") == "primers" and not row["binding"]):
            continue
        if origin and row["origin"] != origin:
            continue
        if term and not any(term in row.get(key, "").casefold() for key in ("label", "description", "notes", "type")):
            continue
        matches.append(row)
    # Default table order is also map order. Retain only the displayed
    # map rows in that case, even for a whole-record viewport.
    if sort == "start":
        matches.sort(key=lambda row: row["start"])
    visible = []
    visible_count = 0
    selected_visible = False
    for row in matches:
        parts = row.get("parts") or [(row["start"], row["end"], row["strand"])]
        if any((a <= last and b >= first) if a <= b else (a <= last or b >= first) for a, b, _ in parts):
            visible_count += 1
            if row is selected:
                selected_visible = True
            if sort != "start" or len(visible) < MAP_LIMIT:
                visible.append(row)
    if sort != "start":
        matches.sort(key=lambda row: row[sort] or 0)
        visible.sort(key=lambda row: row["start"])
    page = min(number("page", 0), max(0, (len(matches) - 1) // PAGE_SIZE))
    if selected and "page" not in params and selected in matches:
        page = matches.index(selected) // PAGE_SIZE
    # Keep a selected hit beyond the display limit in the compact map.
    # Hidden or filtered features must not reappear through the inspector.
    visible = visible[:MAP_LIMIT]
    if selected_visible and selected not in visible:
        visible[-1] = selected
    fields = ("key", "start", "end", "strand", "label", "type", "parts", "color", "binding")
    return {
        "page": page, "count": len(matches), "categories": sorted(categories), "selected": selected,
        "features": matches[page * PAGE_SIZE:(page + 1) * PAGE_SIZE],
        "mapFeatures": [{key: row[key] for key in fields if key in row} for row in visible],
        "omitted": max(0, visible_count - MAP_LIMIT),
    }


def annotation_rows(source, selection, user):
    record = selection.record
    rows = []
    for i, stored in enumerate(record.features):
        feature = {key: value for key, value in stored.items() if key != "search_text"}
        parts = feature["parts"]
        if any(start < 1 or end > len(record.seq) or start > end for start, end, _ in parts):
            continue
        if selection.circular and len(parts) == 2:
            low, high = sorted(parts, key=lambda part: part[0])
            if low[0] == 1 and high[1] == len(record.seq):
                feature.update(start=high[0], end=low[1])
        rows.append(dict(feature, key=f"i{i}", origin="Imported",
                         binding=feature["type"] == "primer_bind"))
    skipped = record.feature_count - len(rows)
    if selection.ambiguous:
        return rows, skipped
    primers = accessible_primers(user)
    local = SequenceFeature.objects.filter(sequence_file=source, record_id=record.id)
    visible_primers = set(primers.filter(pk__in=local.values("primer_id")).values_list("pk", flat=True))
    for feature in local.iterator(chunk_size=256):
        if ((feature.source_revision and feature.source_revision != selection.revision)
                or min(feature.start, feature.end) < 1 or max(feature.start, feature.end) > len(record.seq)
                or (feature.start > feature.end and not selection.circular)):
            skipped += 1
            continue
        binding = feature.feature_type == SequenceFeature.TYPE_PRIMER_BIND or bool(feature.primer_id)
        row = dict(snapshot(feature), key=f"f{feature.pk}", pk=feature.pk, version=feature.version,
                   type="primer_bind" if binding else feature.category,
                   binding=binding, origin="Primer" if binding else "Local",
                   editable=not binding and feature.created_by_id == user.pk and source.uploaded_by_id == user.pk)
        if feature.primer_id in visible_primers:
            row["url"] = link("primer", feature.primer_id)
        rows.append(row)
    results = PrimerBindingResult.objects.filter(
        sequence_file=source, record_id=record.id, primer__in=primers,
    ).select_related("primer").only("start", "end", "strand", "created_at", "primer__primer_name")
    for result in results.iterator(chunk_size=256):
        if not (1 <= result.start <= result.end <= len(record.seq)):
            skipped += 1
            continue
        rows.append(dict(key=f"b{result.pk}", label=result.primer.primer_name, origin="Analysis",
                         recorded=result.created_at.date().isoformat(),
                         type="Binding result", binding=True, start=result.start, end=result.end,
                         strand={"+": 1, "-": -1}.get(result.strand), url=link("primer", result.primer_id)))
    return rows, skipped
