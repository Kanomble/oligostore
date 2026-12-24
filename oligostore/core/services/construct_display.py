"""Stored display data shared by archive verification and the detail view."""
from dataclasses import dataclass, field

from ..models import CloningConstruct


@dataclass(frozen=True)
class CloningCutSitePreview:
    enzyme_name: str
    site_sequence: str
    vector_cut_positions: tuple[int, ...] = field(default_factory=tuple)
    insert_recognition_site_positions: tuple[int, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class CloningJunctionContext:
    label: str
    left_context: str
    right_context: str

    @property
    def display(self) -> str:
        return f"{self.left_context}|{self.right_context}"


@dataclass(frozen=True)
class CloningConstructDetailDisplay:
    junction_context_window: int
    cut_site_previews: tuple[CloningCutSitePreview, ...] = field(default_factory=tuple)
    junction_contexts: tuple[CloningJunctionContext, ...] = field(default_factory=tuple)
    source_errors: tuple[str, ...] = field(default_factory=tuple)


def serialize_detail_display(
    detail_display: CloningConstructDetailDisplay,
) -> dict:
    return {
        "validation_version": 1,
        "junction_context_window": detail_display.junction_context_window,
        "cut_site_previews": [
            {
                "enzyme_name": preview.enzyme_name,
                "site_sequence": preview.site_sequence,
                "vector_cut_positions": list(preview.vector_cut_positions),
                "insert_recognition_site_positions": list(preview.insert_recognition_site_positions),
            }
            for preview in detail_display.cut_site_previews
        ],
        "junction_contexts": [
            {
                "label": junction.label,
                "left_context": junction.left_context,
                "right_context": junction.right_context,
            }
            for junction in detail_display.junction_contexts
        ],
        "source_errors": list(detail_display.source_errors),
    }


def deserialize_detail_display(snapshot: dict) -> CloningConstructDetailDisplay:
    return CloningConstructDetailDisplay(
        junction_context_window=int(
            snapshot.get("junction_context_window", CloningConstruct.JUNCTION_CONTEXT_WINDOW)
        ),
        cut_site_previews=tuple(
            CloningCutSitePreview(
                enzyme_name=str(preview.get("enzyme_name", "")),
                site_sequence=str(preview.get("site_sequence", "")),
                vector_cut_positions=tuple(
                    int(position) for position in preview.get("vector_cut_positions", [])
                ),
                insert_recognition_site_positions=tuple(
                    int(position)
                    for position in preview.get(
                        "insert_recognition_site_positions",
                        preview.get("insert_site_positions", []),
                    )
                ),
            )
            for preview in snapshot.get("cut_site_previews", [])
        ),
        junction_contexts=tuple(
            CloningJunctionContext(
                label=str(junction.get("label", "")),
                left_context=str(junction.get("left_context", "")),
                right_context=str(junction.get("right_context", "")),
            )
            for junction in snapshot.get("junction_contexts", [])
        ),
        source_errors=tuple(str(message) for message in snapshot.get("source_errors", [])),
    )


def _array(data, key, item_type):
    values = data.get(key, [])
    if not isinstance(values, list) or any(type(item) is not item_type for item in values):
        raise ValueError(f"Invalid display array: {key}")
    return values


def validate_archive_display(snapshot):
    """Check optional sections before the historical decoder coerces values."""
    if type(snapshot.get("junction_context_window", CloningConstruct.JUNCTION_CONTEXT_WINDOW)) is not int:
        raise ValueError("Invalid display window")
    _array(snapshot, "source_errors", str)
    for preview in _array(snapshot, "cut_site_previews", dict):
        if not all(isinstance(preview[key], str) for key in ("enzyme_name", "site_sequence")):
            raise ValueError("Invalid preview text")
        for key in ("vector_cut_positions", "insert_recognition_site_positions", "insert_site_positions"):
            _array(preview, key, int)
    for junction in _array(snapshot, "junction_contexts", dict):
        if not all(isinstance(junction[key], str) for key in ("label", "left_context", "right_context")):
            raise ValueError("Invalid context text")
