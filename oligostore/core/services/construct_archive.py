"""Verify stored construct data without consulting mutable source media."""

from hashlib import sha256
from io import StringIO
import json

from Bio import SeqIO


class ArchiveError(ValueError):
    def __init__(self):
        super().__init__("The archived result is incomplete or inconsistent. Export stopped.")


def snapshot_checksum(snapshot):
    # The review already contains the digest of the potentially large export.
    metadata = {k: v for k, v in snapshot.items() if k not in ("genbank", "snapshot_sha256")}
    return sha256(json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _check_source(construct, role, source):
    kind = getattr(construct, f"{role}_source_type")
    field = {"sequence_file": "sequence_file_id", "pcr_product": "pcr_product_id", "template": "template_name"}[kind]
    identifier = getattr(construct, f"{role}_{field}")
    if (
        not identifier
        or source["role"] != role
        or source["choice"] != f"{kind}:{identifier}"
        or source["record"] != getattr(construct, f"{role}_record_id")
        or source["fragment"] != getattr(construct, f"{role}_fragment_index")
    ):
        raise ArchiveError()


def verified_archive(construct):
    """Return the checked record, or None only for a pre-archive construct."""
    snapshot = getattr(construct, "detail_display_snapshot", None)
    expected = getattr(construct, "archive_version", None)
    if snapshot is None and expected is None:
        return None
    if not isinstance(snapshot, dict):
        raise ArchiveError()
    if expected is None and not {"review", "genbank", "snapshot_sha256"}.intersection(snapshot):
        return None
    try:
        review = snapshot["review"]
        if type(review["version"]) is not int or (expected is not None and review["version"] != expected):
            raise ArchiveError()
        result = review["result"]
        content = snapshot["genbank"]
        if review["version"] == 2:
            if snapshot["snapshot_sha256"] != snapshot_checksum(snapshot):
                raise ArchiveError()
        elif review["version"] != 1 or "snapshot_sha256" in snapshot:
            raise ArchiveError()
        if review["plan"] != {
            "strategy": construct.assembly_strategy,
            "left": construct.left_enzyme,
            "right": construct.right_enzyme,
        }:
            raise ArchiveError()
        for role, source in zip(("vector", "insert"), review["sources"], strict=True):
            _check_source(construct, role, source)
        if (
            result["length"] != construct.assembled_length
            or result["length"] != len(construct.assembled_sequence)
            or result["circular"] != construct.is_circular
            or result["sha256"] != sha256(construct.assembled_sequence.encode()).hexdigest()
            or result["export_sha256"] != sha256(content.encode()).hexdigest()
        ):
            raise ArchiveError()
        record = SeqIO.read(StringIO(content), "genbank")
        if (
            str(record.seq).upper() != construct.assembled_sequence
            or record.annotations.get("topology") != ("circular" if construct.is_circular else "linear")
        ):
            raise ArchiveError()
        return record
    except ArchiveError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ArchiveError() from exc
