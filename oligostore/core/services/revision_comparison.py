"""Compare saved metadata without resolving or exposing current source files."""
from collections import Counter
import json

from .construct_archive import verified_archive


def revision_fields(construct, annotations=None):
    record = verified_archive(construct)
    if record is None:
        return None
    if annotations is not None:
        annotations.update(
            (feature.type, str(feature.location), json.dumps(feature.qualifiers, sort_keys=True, ensure_ascii=False))
            for feature in record.features
        )
    review = construct.detail_display_snapshot["review"]
    fields = {
        "Name": construct.name,
        "Description": construct.description,
        "Archive version": review["version"],
        "Strategy": construct.get_assembly_strategy_display(),
        "Left enzyme": construct.left_enzyme,
        "Right enzyme": construct.right_enzyme,
        "Length (bp)": construct.assembled_length,
        "Topology": "Circular" if construct.is_circular else "Linear",
        "Result SHA-256": review["result"]["sha256"],
        "Export SHA-256": review["result"]["export_sha256"],
    }
    for source in review["sources"]:
        role = source["role"].capitalize()
        for key, label in (
            ("name", "name"), ("choice", "source"), ("record", "record"),
            ("fragment", "fragment"), ("circular", "circular"), ("sha256", "SHA-256"),
        ):
            fields[f"{role} {label}"] = source.get(key)
    return fields


def compare_archives(left, right):
    old, new = Counter(), Counter()
    before = revision_fields(left, old)
    after = revision_fields(right, new) if right else None
    if before is None or (right and after is None):
        return None
    if not right:
        return {}
    return {
        "changes": [(key, value, after[key]) for key, value in before.items() if value != after[key]],
        "annotation_changes": [
            (side, kind, location, tags, count)
            for side, delta in (("Left only", old - new), ("Right only", new - old))
            for (kind, location, tags), count in delta.items()
        ],
    }
