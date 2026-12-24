"""Permission-aware saved record queries for list, search and individual reads."""

from django.db.models import Case, F, Q, TextField, Value, When
from django.db.models.fields.json import KeyTextTransform

from ..access import accessible_cloning_constructs, accessible_pcr_products, accessible_sequence_files


def _source_name(role, index):
    return Case(
        When(has_archive=True, then=KeyTextTransform.from_lookup(
            f"detail_display_snapshot__review__sources__{index}__name"
        )),
        When(sources_unavailable=True, then=Value("")),
        When(~Q(**{f"{role}_template_name": ""}), then=F(f"{role}_template_name")),
        When(Q(**{f"{role}_sequence_file_id__isnull": False}), then=F(f"{role}_sequence_file__name")),
        default=F(f"{role}_pcr_product__name"),
        output_field=TextField(),
    )


def construct_reads(user):
    files = accessible_sequence_files(user)
    # Historical exports also read the product's parent file and its annotations.
    products = accessible_pcr_products(user).filter(sequence_file__in=files)
    allowed = Q()
    for role in ("vector", "insert"):
        for field, accessible in (("sequence_file", files), ("pcr_product", products)):
            key = f"{role}_{field}_id"
            allowed &= Q(**{f"{key}__isnull": True}) | Q(**{f"{key}__in": accessible})

    return accessible_cloning_constructs(user).annotate(
        has_archive=Q(archive_version__isnull=False)
        | Q(detail_display_snapshot__has_any_keys=["genbank", "review", "snapshot_sha256"]),
    ).annotate(
        sources_unavailable=Case(When(has_archive=True, then=Value(False)), default=~allowed),
    ).annotate(
        _vector_display_name=_source_name("vector", 0),
        _insert_display_name=_source_name("insert", 1),
    )


def construct_list_rows(user):
    return construct_reads(user).defer("assembled_sequence", "detail_display_snapshot").annotate(
        _has_validation_version=Q(detail_display_snapshot__has_key="validation_version"),
        has_archive_fields=Q(detail_display_snapshot__has_keys=["review", "genbank"]) & (
            Q(archive_version__isnull=True)
            | Q(archive_version=1, detail_display_snapshot__review__version=1)
            | Q(archive_version=2, detail_display_snapshot__review__version=2,
                detail_display_snapshot__has_key="snapshot_sha256")
        ),
    )
