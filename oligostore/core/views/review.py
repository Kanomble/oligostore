from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from ..access import accessible_sequence_files
from ..services.file_review import ImportUnavailable, import_summary, read_import


@login_required
@require_safe
def sequencefile_review(request, sequencefile_id):
    source = get_object_or_404(accessible_sequence_files(request.user), pk=sequencefile_id)
    context = {"source": source}
    try:
        records, warning_count = read_import(source)
    except ImportUnavailable as exc:
        context["error"] = str(exc)
        return render(request, "core/sequencefile_review.html", context, status=422)
    context["report"] = import_summary(source, records, warning_count)
    return render(request, "core/sequencefile_review.html", context)
