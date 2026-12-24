"""Persistent, replaceable search metadata for workspace uploads."""
from itertools import islice
import os

from django.db import transaction

from ..models import SequenceFile, WorkspaceFileIndex, WorkspaceSearchEntry
from .file_review import ImportUnavailable
from .workspace_annotations import revision_for
from .workspace_index import indexed_upload, stream_matches, file_identity, reliable_identity

# Increment when parser settings or the searchable projection change.
CATALOG_VERSION = 1


def source_stamp(source):
    try:
        path = source.file.path
        stamp = file_identity(os.stat(path))
        if not os.access(path, os.R_OK):
            raise ImportUnavailable("Source is unreadable.")
        return list(stamp) if reliable_identity(stamp) else None
    except NotImplementedError:
        return None
    except (OSError, ValueError) as exc:
        raise ImportUnavailable("Source is unavailable.") from exc


def current_catalog(source, stamp):
    index = getattr(source, "workspace_index", None)
    if not (index and index.version == CATALOG_VERSION and index.file_name == source.file.name
            and index.file_type == source.file_type and index.identity == stamp):
        return None
    if stamp is None:
        try:
            with source.file.storage.open(source.file.name, "rb") as stream:
                if not stream_matches(stream, index.checksum):
                    return None
        except OSError as exc:
            raise ImportUnavailable("Source is unavailable.") from exc
    return index


def _entries(source, catalog, upload):
    for number, record in enumerate(upload.records, 1):
        if "\x00" in record.search_text:
            raise ImportUnavailable("Invalid record text.")
        unique = (record.id and record.id != "<unknown id>" and len(record.id) <= 255
                  and upload.identifiers[record.id] == 1)
        revision = revision_for(source, upload.checksum, number) if unique else ""
        yield WorkspaceSearchEntry(
            catalog=catalog, number=number, record_id=record.id, ordinal=-1,
            label=record.description, search_text=record.search_text, local_revision=revision,
        )
        for ordinal, feature in enumerate(record.features):
            if "\x00" in feature["search_text"]:
                raise ImportUnavailable("Invalid feature text.")
            yield WorkspaceSearchEntry(
                catalog=catalog, number=number, record_id=record.id, ordinal=ordinal,
                label=feature["label"], search_text=feature["search_text"],
            )


@transaction.atomic
def refresh_catalog(source_id, *, force=False):
    """Serialize competing builders and publish a complete generation on commit."""
    try:
        # Fetch the generation in a separate statement after acquiring the
        # lock. A join could still see the snapshot from before the wait.
        source = SequenceFile.objects.select_for_update().get(pk=source_id)
    except SequenceFile.DoesNotExist as exc:
        raise ImportUnavailable("Source no longer exists.") from exc
    stamp = source_stamp(source)
    if not force:
        existing = current_catalog(source, stamp)
        if existing:
            return existing, False
    upload = indexed_upload(source, search_only=True, verify_bytes=True, force=force)
    WorkspaceFileIndex.objects.filter(source=source).delete()
    catalog = WorkspaceFileIndex.objects.create(
        source=source, version=CATALOG_VERSION, file_name=source.file.name, file_type=source.file_type,
        identity=stamp, checksum=upload.checksum,
    )
    entries = _entries(source, catalog, upload)
    while batch := list(islice(entries, 500)):
        WorkspaceSearchEntry.objects.bulk_create(batch)
    if source_stamp(source) != stamp:
        raise ImportUnavailable("Source changed during indexing.")
    return catalog, True
