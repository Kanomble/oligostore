"""Read-only inventory of fields exposed by the configured import parser."""
from collections import Counter
from io import BufferedReader, RawIOBase, TextIOWrapper
from hashlib import sha256
from tempfile import SpooledTemporaryFile
from pathlib import Path
from struct import error as StructError
import warnings
from xml.parsers.expat import ExpatError

from Bio import BiopythonParserWarning

from .sequence_loader import load_sequences, resolve_sequence_format
from .sequence_records import extract_record_features, extract_user_features


class ImportUnavailable(ValueError):
    pass


class _DigestReader(RawIOBase):
    """Hash the original bytes below the text decoder as the parser advances."""

    def __init__(self, stream, digest):
        self.stream = stream
        self.digest = digest

    def readable(self):
        return True

    def readinto(self, buffer):
        size = self.stream.readinto(buffer)
        self.digest.update(memoryview(buffer)[:size])
        return size


def stream_import(stream, file_type, consume):
    """Consume one record at a time, retaining parser notices and the file digest."""
    digest = sha256()
    try:
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("always", BiopythonParserWarning)
            if resolve_sequence_format(file_type) == "snapgene":
                # The binary reader may seek. Fingerprint an exact seekable snapshot.
                with SpooledTemporaryFile(max_size=2**20) as copy:
                    for chunk in stream.chunks():
                        digest.update(chunk)
                        copy.write(chunk)
                    copy.seek(0)
                    result = consume(load_sequences(copy, file_type))
            else:
                reader = BufferedReader(_DigestReader(stream, digest), buffer_size=128 * 1024)
                with TextIOWrapper(reader) as text:
                    result = consume(load_sequences(text, file_type))
                    while text.read(128 * 1024):
                        pass
    except (OSError, ValueError, IndexError, KeyError, StructError, EOFError, ExpatError) as exc:
        raise ImportUnavailable("Unable to read this file. Check its availability and selected format.") from exc
    if not result:
        raise ImportUnavailable("No records were found. Check the file and selected format.")
    return result, len(notices), digest.hexdigest()


def read_import(source, *, with_revision=False):
    try:
        if with_revision:
            with source.file.open("rb") as stream:
                return stream_import(stream, source.file_type, tuple)
        # A cached parse cannot reproduce parser warnings. Read independently
        # so the report is consistent even after someone opens the viewer.
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("always", BiopythonParserWarning)
            records = tuple(load_sequences(source.file.path, source.file_type))
    except ImportUnavailable:
        raise
    except (OSError, ValueError, IndexError, KeyError, StructError, EOFError, ExpatError) as exc:
        raise ImportUnavailable("Unable to read this file. Check its availability and selected format.") from exc
    if not records:
        raise ImportUnavailable("No records were found. Check the file and selected format.")
    return records, len(notices)


def import_summary(source, records, warning_count):
    identifiers = Counter(str(record.id) for record in records)
    extra_fields = set()
    missing = Counter()
    for record in records:
        if not record.id or record.id == "<unknown id>":
            missing["identifier"] += 1
        if not record.description or record.description in (record.id, "<unknown description>"):
            missing["description"] += 1
        if not record.annotations.get("topology"):
            missing["topology"] += 1
        extra_fields.update(set(record.annotations) - {"topology"})
        extra_fields.update(record.letter_annotations)
        if record.dbxrefs:
            extra_fields.add("dbxrefs")
        for feature in record.features:
            if feature.location is None:
                missing["annotation location"] += 1
            extra_fields.update(
                set(feature.qualifiers) - {"label", "gene", "product", "note", "function"}
            )
    return {
        "filename": Path(source.file.name).name,
        "count": len(records),
        "warning_count": warning_count,
        "identifiers": identifiers,
        "duplicates": sum(count > 1 for count in identifiers.values()),
        "missing": sorted(missing.items()),
        "extra_fields": sorted(extra_fields),
    }


def review_annotations(source, record, *, ambiguous, origin, query, revision=""):
    rows = []
    if origin != "local":
        rows.extend(dict(feature, origin="Imported") for feature in extract_record_features(record))
    # Local annotations refer to identifiers, so there is no reliable mapping
    # to a specific occurrence of a repeated identifier.
    if origin != "imported" and not ambiguous:
        rows.extend(dict(feature, origin="Local") for feature in extract_user_features(
            source, record.id, revision=revision,
        ))
    term = query.casefold()
    return [
        row for row in rows
        if not term or any(term in row[key].casefold() for key in ("label", "type", "description"))
    ]
