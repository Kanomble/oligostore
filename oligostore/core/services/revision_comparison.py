"""Compare saved metadata without resolving or exposing current source files."""
from .construct_archive import verified_archive


def revision_fields(construct):
    if verified_archive(construct) is None:
        return None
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
