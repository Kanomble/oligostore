from urllib.parse import urlencode

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from ..access import accessible_cloning_constructs, accessible_sequence_files
from ..services.construct_archive import ArchiveError
from ..services.file_review import ImportUnavailable, import_summary, review_annotations
from ..services.revision_comparison import compare_archives
from ..services.workspace_annotations import select_record
from .utils import paginate_queryset


class ReviewFilter(forms.Form):
    q = forms.CharField(max_length=120, required=False)
    origin = forms.ChoiceField(
        choices=[("", "All annotations"), ("imported", "Imported"), ("local", "Local")],
        required=False,
    )


@login_required
@require_POST
def sequencefile_review_filter(request, sequencefile_id):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=sequencefile_id)
    form = ReviewFilter(request.POST)
    action = request.POST.get("action")
    if not form.is_valid() or action not in ("save", "forget"):
        return HttpResponseBadRequest("Invalid review filter.")
    saved = request.session.get("review_filters", {})
    saved.pop(str(source.pk), None)
    if action == "save":
        saved[str(source.pk)] = form.cleaned_data
        if len(saved) > 20:
            saved.pop(next(iter(saved)))
    request.session["review_filters"] = saved
    url = reverse("sequencefile_review", args=[source.pk])
    return redirect(url + "?" + urlencode({**form.cleaned_data, "record": request.POST.get("record", "1")}))


@login_required
@require_safe
def sequencefile_review(request, sequencefile_id):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=sequencefile_id)
    context = {"source": source}
    try:
        selected = select_record(source, request.GET.get("record", 1), report=True)
        records, warning_count = selected.records, selected.warnings
    except ImportUnavailable as exc:
        context["error"] = str(exc)
        return render(request, "core/sequencefile_review.html", context, status=422)
    except ValueError:
        return HttpResponseBadRequest("Invalid record number.")
    report = import_summary(source, records, warning_count)
    number = selected.number
    form = ReviewFilter(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest("Invalid record number or annotation filter.")
    record = selected.record
    ambiguous = selected.ambiguous
    filters = form.cleaned_data
    rows = review_annotations(
        source, record, ambiguous=ambiguous, origin=filters["origin"], query=filters["q"],
        revision=selected.revision,
    )
    page, query_string = paginate_queryset(request, rows)
    saved = request.session.get("review_filters", {}).get(str(source.pk))
    context.update(
        report=report, record=record, number=number, ambiguous=ambiguous,
        record_ids=[row.id for row in records], filters=filters,
        filter_query=urlencode(filters), saved_query=urlencode(saved) if saved else "",
        page_obj=page, query_string=query_string,
    )
    return render(request, "core/sequencefile_review.html", context)


@login_required
@require_safe
def compare_constructs(request, construct_id, other_id=None):
    visible = accessible_cloning_constructs(request.user)
    left = get_object_or_404(visible, pk=construct_id)
    candidates = visible.exclude(pk=left.pk)
    right = get_object_or_404(candidates, pk=other_id) if other_id is not None else None
    template = "core/compare_constructs.html"
    context = {"left": left, "right": right}
    try:
        comparison = compare_archives(left, right)
    except ArchiveError:
        context["error"] = "Archive unavailable. A saved record failed its integrity check."
        return render(request, template, context, status=409)
    if comparison is None:
        context["error"] = "Comparison requires two archived records. A historical record has no archive."
        return render(request, template, context, status=409)
    if right:
        context.update(comparison)
    else:
        candidates = candidates.filter(archive_version__in=[1, 2]).only("name", "created_at")
        query = request.GET.get("q", "").strip()
        if query:
            candidates = candidates.filter(name__icontains=query)
        context["page_obj"], context["query_string"] = paginate_queryset(
            request, candidates.order_by("-created_at", "-pk")
        )
    return render(request, template, context)
