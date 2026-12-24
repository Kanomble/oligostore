import os
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.views.decorators.http import require_POST
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.utils.text import slugify

from ..access import accessible_projects, accessible_sequence_files
from ..services.project_inventory import membership, project_events, project_inventory, project_primers
from ..services.workspace import COLLECTIONS, link, records, remember
from ..forms import ProjectForm
from ..models import Project, WorkspaceEvent
from ..services.creation import create_owned_project
from ..services.listing import apply_ordering, apply_search
from .utils import paginate_queryset


def _get_member_project(request, project_id):
    return accessible_projects(request.user).filter(pk=project_id).first()


def _project_member_forbidden(message):
    return HttpResponseForbidden(message)


@login_required
@require_POST
@transaction.atomic
def project_membership(request, project_id, kind, pk, action):
    if kind not in COLLECTIONS or not COLLECTIONS[kind].relation or action not in ("add", "remove"):
        raise Http404
    project = get_object_or_404(Project.objects.select_for_update(), pk=project_id,
                                pk__in=accessible_projects(request.user))
    target = get_object_or_404(records(request.user, kind), pk=pk)
    members = membership(project, kind)
    adding = action == "add"
    if members.filter(pk=pk).exists() != adding:
        if adding:
            members.add(target)
        else:
            members.remove(target)
        WorkspaceEvent.objects.create(
            project=project, actor=request.user, action="Added" if adding else "Removed",
            kind=kind, target_id=pk, changes={"label": getattr(target, COLLECTIONS[kind].label)},
        )
    response = redirect("project_dashboard", project_id=project_id)
    if request.GET:
        response["Location"] += "?" + request.GET.urlencode()
    return response


# Retain the original named endpoints for existing integrations.
def project_add_primerpair(request, project_id, pair_id):
    return project_membership(request, project_id, "pair", pair_id, "add")


def project_remove_primerpair(request, project_id, pair_id):
    return project_membership(request, project_id, "pair", pair_id, "remove")


def project_add_sequencefile(request, project_id, sequencefile_id):
    return project_membership(request, project_id, "file", sequencefile_id, "add")


def project_remove_sequencefile(request, project_id, sequencefile_id):
    return project_membership(request, project_id, "file", sequencefile_id, "remove")


def project_add_pcr_product(request, project_id, pcr_product_id):
    return project_membership(request, project_id, "product", pcr_product_id, "add")


def project_remove_pcr_product(request, project_id, pcr_product_id):
    return project_membership(request, project_id, "product", pcr_product_id, "remove")


@login_required
def project_dashboard(request, project_id):
    project = _get_member_project(request, project_id)
    if project is None:
        return _project_member_forbidden("You do not have access to this project.")
    remember(request, "project", project.pk)
    counts, rows = project_inventory(request.user, project, request.GET)
    page, query = paginate_queryset(request, rows, per_page=20)
    products = [item["target"] for item in page if item["kind"] == "product"]
    files = dict(records(request.user, "product").filter(
        pk__in=products, sequence_file__in=accessible_sequence_files(request.user),
    ).values_list("pk", "sequence_file_id"))
    for item in page:
        kind, pk = item["kind"], item["target"]
        item.update(url=link(kind, pk), title=COLLECTIONS[kind].title)
        if kind == "product":
            item["file"] = files.get(pk)
    return render(request, "core/project_dashboard.html", {
        "project": project, "counts": counts, "page_obj": page, "query_string": query,
        "events": project_events(request.user, project), "adding": request.GET.get("mode") == "add",
    })


@login_required
def project_primer_list(request, project_id):
    project = _get_member_project(request, project_id)
    if project is None:
        return _project_member_forbidden("You do not have access to this project.")

    primers = project_primers(project, request.user)

    q = request.GET.get("q")
    primers = apply_search(
        primers,
        q,
        ["primer_name", "sequence", "creator__username"],
    )

    order = request.GET.get("order", "created_desc")
    allowed_orders = {
        "name": "primer_name",
        "name_desc": "-primer_name",
        "created": "created_at",
        "created_desc": "-created_at",
        "length": "length",
        "length_desc": "-length",
        "gc": "gc_content",
        "gc_desc": "-gc_content",
        "tm": "tm",
        "tm_desc": "-tm",
    }
    primers = apply_ordering(primers, order, allowed_orders, "-created_at")
    page_obj, query_string = paginate_queryset(request, primers)
    return render(
        request,
        "core/project_primer_list.html",
        {
            "project": project,
            "primers": page_obj,
            "page_obj": page_obj,
            "query_string": query_string,
        },
    )


@login_required
def project_download_sequence_files(request, project_id):
    project = _get_member_project(request, project_id)
    if project is None:
        return _project_member_forbidden("You do not have access to this project.")

    sequence_files = accessible_sequence_files(request.user).filter(projects=project)
    if not sequence_files.exists():
        messages.error(request, "No sequence files are associated with this project.")
        return redirect("project_dashboard", project_id=project_id)

    archive_buffer = BytesIO()
    with ZipFile(archive_buffer, "w", ZIP_DEFLATED) as archive:
        for sequence_file in sequence_files:
            if not sequence_file.file:
                continue
            filename = os.path.basename(sequence_file.file.name)
            with sequence_file.file.open("rb") as file_handle:
                archive.writestr(filename, file_handle.read())

    archive_buffer.seek(0)
    filename = f"{slugify(project.name) or 'project'}-sequence-files.zip"
    response = HttpResponse(archive_buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@login_required
def project_create(request):
    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            create_owned_project(form=form, user=request.user)
            return redirect("project_list")
    else:
        form = ProjectForm()

    return render(request, "core/project_form.html", {"form": form})


@login_required(login_url="login")
def project_list(request):
    projects = accessible_projects(request.user)

    q = request.GET.get("q")
    projects = apply_search(projects, q, ["name", "description"])

    order = request.GET.get("order", "created_desc")
    allowed_orders = {
        "name": "name",
        "name_desc": "-name",
        "created": "created_at",
        "created_desc": "-created_at",
    }
    projects = apply_ordering(projects, order, allowed_orders, "-created_at")
    page_obj, query_string = paginate_queryset(request, projects)
    return render(
        request,
        "core/project_list.html",
        {
            "projects": page_obj,
            "page_obj": page_obj,
            "query_string": query_string,
        },
    )
