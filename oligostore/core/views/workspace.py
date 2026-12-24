from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from ..services.construct_archive import ArchiveError, verified_archive
from ..models import WorkspaceEvent
from ..services.construct_reads import construct_reads
from ..services.project_inventory import project_events
from ..services.provenance import neighbors
from ..services.listing import apply_search
from ..services.workspace import COLLECTIONS, entry, inventory, records, remember
from ..services.workspace_search import search_uploads
from .utils import paginate_queryset


def overview(request):
    groups = []
    for kind, spec in COLLECTIONS.items():
        qs = inventory(request.user, kind)
        groups.append({"kind": kind, "spec": spec, "count": qs.count(),
                       "rows": [entry(kind, obj) for obj in qs.order_by("-pk")[:4]]})
    return render(request, "core/workspace/overview.html", {"groups": groups})


def archive_status(obj):
    try:
        if verified_archive(obj) is not None:
            return "Verified archive"
        return "Legacy unverified" if obj.is_unverified_legacy else "Historical"
    except ArchiveError:
        return "Archive unavailable"


@login_required
@require_safe
def history(request):
    rows = apply_search(inventory(request.user, "construct"), request.GET.get("q"), ["name", "description"])
    page, query = paginate_queryset(request, rows.defer(None).order_by("-created_at", "-pk"))
    items = [dict(entry("construct", obj), status=archive_status(obj)) for obj in page]
    return render(request, "core/workspace/history.html", {
        "items": items, "page_obj": page, "query_string": query,
        "events": project_events(request.user),
        "annotations": WorkspaceEvent.objects.filter(sequence_file__in=records(request.user, "file"))
            .select_related("actor", "sequence_file")[:15],
        "imports": records(request.user, "file").order_by("-uploaded_at")[:8],
    })


@login_required
@require_safe
def search(request):
    term = request.GET.get("term", "").replace("\x00", "").strip()[:120]
    groups = []
    context = {"groups": groups, "term": term}
    if term:
        for kind, spec in COLLECTIONS.items():
            qs = inventory(request.user, kind)
            fields = [spec.label]
            if kind not in ("primer", "product"):
                fields.append("description")
            if kind == "product":
                fields.append("record_id")
            if kind == "construct":
                fields.extend(["vector_record_id", "insert_record_id"])
            qs = apply_search(qs, term, fields).order_by(spec.label, "pk")
            page = Paginator(qs, 15).get_page(request.GET.get(kind))
            rows = [entry(kind, obj) for obj in page]
            if rows:
                groups.append({"spec": spec, "rows": rows, "kind": kind, "page": page})
        try:
            number = max(1, int(request.GET.get("page", 1)))
        except ValueError:
            number = 1
        matches = search_uploads(request.user, term, number)
        params = request.GET.copy()
        params.pop("page", None)
        context.update(search=matches, page_obj=matches.rows, query_string=params.urlencode())
    return render(request, "core/workspace/search.html", context)


@login_required
@require_safe
def record(request, kind, pk):
    source = construct_reads(request.user) if kind == "construct" else inventory(request.user, kind)
    obj = get_object_or_404(source, pk=pk)
    remember(request, kind, pk)
    data = {"obj": obj, "item": entry(kind, obj), "neighbors": neighbors(request.user, kind, obj)}
    if kind == "construct":
        data["status"] = archive_status(obj)
    return render(request, "core/workspace/record.html", data)
