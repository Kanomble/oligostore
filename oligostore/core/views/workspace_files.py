from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from ..access import accessible_sequence_files, editable_sequence_files
from ..models import SequenceFeature, WorkspaceEvent
from ..services.file_review import ImportUnavailable
from ..services.sequence_records import extract_restriction_sites_in_range
from ..services.workspace import inventory, link, records, remember
from ..services.workspace_annotations import (
    AnnotationForm, CATEGORIES, annotation_page, annotation_rows, needs_paging, select_record, snapshot,
)

WINDOW = 4096


@login_required
@require_safe
@never_cache
def viewer(request, pk):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=pk)
    try:
        selected = select_record(source, request.GET.get("record", 1), identifier=request.GET.get("identifier"))
    except ImportUnavailable as exc:
        return render(request, "core/workspace/viewer.html", {"source": source, "error": str(exc)}, status=422)
    except ValueError:
        return HttpResponseBadRequest("Invalid record number.")
    remember(request, "file", pk, number=selected.number)
    record = selected.record
    rows, skipped = annotation_rows(source, selected, request.user)
    editable = selected.available and not selected.ambiguous and source.uploaded_by_id == request.user.pk
    events = WorkspaceEvent.objects.filter(sequence_file=source, record_id=record.id).select_related("actor")
    payload = {
        "number": selected.number, "revision": selected.revision, "length": len(record.seq),
        "circular": selected.circular, "total": len(rows), "available": selected.available,
        "editable": editable, "window": WINDOW,
        "initial": str(record.seq[:WINDOW]) if selected.available else "",
        "region": reverse("workspace_region", args=[pk]),
        "products": reverse("workspace_saved_products", args=[pk]) if not selected.ambiguous else None,
    }
    if needs_paging(rows):
        payload["pages"] = reverse("workspace_features", args=[pk])
        payload.update(annotation_page(rows, request.GET, len(record.seq)))
    else:
        payload["features"] = rows
    return render(request, "core/workspace/viewer.html", {
        "source": source, "selection": selected, "record": record, "data": payload,
        "skipped": skipped, "categories": CATEGORIES, "editable": editable,
        "events": [] if selected.ambiguous else events[:50],
    })


@login_required
@require_safe
@never_cache
def features(request, pk):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=pk)
    try:
        selected = select_record(source, request.GET.get("record"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Record unavailable."}, status=400)
    if request.GET.get("revision") != selected.revision:
        return JsonResponse({"error": "File changed. Reload the record."}, status=409)
    rows, _ = annotation_rows(source, selected, request.user)
    return JsonResponse(annotation_page(rows, request.GET, len(selected.record.seq)))


@login_required
@require_safe
@never_cache
def products(request, pk):
    """Bounds permit display only. Products have no historical revision or topology."""
    source = get_object_or_404(accessible_sequence_files(request.user), pk=pk)
    try:
        selected = select_record(source, request.GET.get("record"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Record unavailable."}, status=400)
    if selected.ambiguous or request.GET.get("revision") != selected.revision:
        return JsonResponse({"error": "Record ambiguous or changed. Reload the file."}, status=409)

    term = request.GET.get("q", "").replace("\x00", "").strip()[:100]
    projects = records(request.user, "project").only("name").order_by("name", "pk")
    saved = inventory(request.user, "product").filter(
        sequence_file=source, record_id=selected.record.id,
    )
    if term:
        saved = saved.filter(name__icontains=term)
    ordering = ("name", "pk") if request.GET.get("order") == "name" else ("-created_at", "-pk")
    saved = saved.order_by(*ordering).prefetch_related(
        Prefetch("projects", queryset=projects[:6], to_attr="visible_projects"),
    )
    page = Paginator(saved, 20).get_page(request.GET.get("page"))
    limit = len(selected.record.seq) if selected.circular and selected.available else 0
    rows = [{
        "key": str(product.pk), "label": product.name, "url": link("product", product.pk),
        "interval": ({"start": product.start, "end": product.end}
                     if 1 <= product.start <= limit and 1 <= product.end <= limit else None),
        "owner": product.creator.get_username(), "date": product.created_at.date().isoformat(),
        "length": product.length,
        "projects": [{"label": project.name, "url": link("project", project.pk)}
                     for project in product.visible_projects[:5]],
        "more_projects": len(product.visible_projects) > 5,
    } for product in page]
    return JsonResponse({"rows": rows, "page": page.number, "pages": page.paginator.num_pages,
                         "count": page.paginator.count})


@login_required
@require_safe
@never_cache
def region(request, pk):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=pk)
    try:
        selected = select_record(source, request.GET.get("record"))
        start, end = int(request.GET["start"]), int(request.GET["end"])
    except (TypeError, ValueError, KeyError):
        return JsonResponse({"error": "Record or range unavailable."}, status=400)
    if request.GET.get("revision") != selected.revision or not selected.available:
        return JsonResponse({"error": "Source changed or unavailable. Reload the record."}, status=409)
    length = len(selected.record.seq)
    if not (1 <= start <= end <= length and end - start < WINDOW):
        return JsonResponse({"error": "Invalid range."}, status=400)
    text = str(selected.record.seq[start - 1:end])
    if request.GET.get("sites") == "1":
        return JsonResponse({"sites": extract_restriction_sites_in_range(text.upper(), start, end, length)})
    return JsonResponse({"sequence": text})


@login_required
@require_POST
@transaction.atomic
def annotation(request, pk):
    source = get_object_or_404(editable_sequence_files(request.user).select_for_update(), pk=pk)
    data = request.POST
    try:
        selected = select_record(source, data.get("record"), verify_bytes=True)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Record unavailable."}, status=400)
    if (not selected.available or selected.ambiguous or selected.revision != data.get("revision")
            or selected.record.id != data.get("record_id")):
        return JsonResponse({"error": "Ambiguous or changed record. Reload before editing."}, status=409)
    action = data.get("action")
    if action not in ("create", "edit", "delete"):
        return JsonResponse({"error": "Invalid action."}, status=400)
    before = None
    if action == "create":
        feature = SequenceFeature(sequence_file=source, created_by=request.user, record_id=selected.record.id,
                                  feature_type=SequenceFeature.TYPE_CUSTOM)
    else:
        try:
            feature_id = int(data.get("feature"))
        except (ValueError, TypeError):
            return JsonResponse({"error": "Invalid annotation."}, status=400)
        feature = get_object_or_404(
            SequenceFeature.objects.select_for_update(), pk=feature_id, sequence_file=source,
            record_id=selected.record.id, created_by=request.user, primer__isnull=True,
            feature_type=SequenceFeature.TYPE_CUSTOM,
        )
        if (feature.source_revision not in ("", selected.revision)
                or str(feature.version) != data.get("version")):
            return JsonResponse({"error": "Annotation changed. Reload before editing."}, status=409)
        before = snapshot(feature)
    if action == "delete":
        if data.get("confirm") != "yes":
            return JsonResponse({"error": "Confirm deletion."}, status=400)
        feature_id = feature.pk
        feature.delete()
        after = None
    else:
        form = AnnotationForm(selected, data)
        if not form.is_valid():
            return JsonResponse({"error": " ".join(
                f"{key if key != '__all__' else ''} {msg}" for key, errors in form.errors.items() for msg in errors
            )}, status=400)
        for key, value in form.cleaned_data.items():
            setattr(feature, key, value)
        if before:
            feature.version += 1
        feature.source_revision = selected.revision
        feature.save()
        feature_id, after = feature.pk, snapshot(feature)
    WorkspaceEvent.objects.create(
        sequence_file=source, actor=request.user, record_id=selected.record.id, kind="annotation",
        target_id=feature_id, action={"create": "Created", "edit": "Edited", "delete": "Deleted"}[action],
        changes={"before": before, "after": after, "checksum": selected.checksum},
    )
    return JsonResponse({"feature": feature_id})
