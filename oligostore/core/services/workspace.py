"""Common, permission-scoped record directory for the workspace."""
from dataclasses import dataclass
from typing import Callable

from django.http import Http404
from django.urls import reverse

from .. import access


@dataclass(frozen=True)
class Collection:
    title: str
    visible: Callable
    listing: str
    relation: str = ""
    label: str = "name"
    date: str = "created_at"


COLLECTIONS = {
    "project": Collection("Projects", access.accessible_projects, "project_list"),
    "file": Collection("Sequence files", access.accessible_sequence_files, "sequencefile_list",
                       "sequence_files", date="uploaded_at"),
    "primer": Collection("Primers", access.accessible_primers, "primer_list", "primers", "primer_name"),
    "pair": Collection("Primer pairs", access.accessible_primer_pairs, "primerpair_list", "primerpairs", date=""),
    "product": Collection("PCR products", access.accessible_pcr_products, "pcrproduct_list", "pcr_products"),
    "construct": Collection("Cloning constructs", access.accessible_cloning_constructs,
                            "cloning_construct_list", "constructs"),
}


def records(user, kind):
    if kind not in COLLECTIONS:
        raise Http404
    qs = COLLECTIONS[kind].visible(user)
    if kind == "construct":
        return qs.defer("assembled_sequence", "detail_display_snapshot")
    if kind in ("primer", "product"):
        return qs.defer("sequence")
    return qs


def link(kind, pk):
    if kind == "file":
        return reverse("workspace_file", args=[pk])
    if kind == "project":
        return reverse("project_dashboard", args=[pk])
    return reverse("workspace_record", args=[kind, pk])


def entry(kind, obj):
    spec = COLLECTIONS[kind]
    owner = obj.uploaded_by if kind == "file" else obj.creator
    return {"kind": kind, "id": obj.pk, "label": getattr(obj, spec.label), "title": spec.title,
            "url": link(kind, obj.pk), "owner": owner, "date": getattr(obj, spec.date, None)}


def inventory(user, kind):
    return records(user, kind).select_related("uploaded_by" if kind == "file" else "creator")


def remember(request, kind, pk, *, number=None):
    key = [kind, pk]
    previous = request.session.get("workspace_recent", [])
    recent = [key] + [item for item in previous if item != key][:5]
    if recent != previous:
        request.session["workspace_recent"] = recent
    if number is not None:
        numbers = request.session.get("workspace_file_numbers", {})
        numbers[str(pk)] = number
        request.session["workspace_file_numbers"] = {
            str(i): numbers[str(i)] for k, i in recent if k == "file" and str(i) in numbers
        }


def recent_records(request):
    recent = request.session.get("workspace_recent", [])
    items = {}
    for kind in COLLECTIONS:
        ids = [pk for k, pk in recent if k == kind]
        if ids:
            for obj in records(request.user, kind).filter(pk__in=ids).values("pk", COLLECTIONS[kind].label):
                pk = obj["pk"]
                url = link(kind, pk)
                if kind == "file":
                    number = request.session.get("workspace_file_numbers", {}).get(str(pk), 1)
                    url += f"?record={number}"
                items[kind, pk] = {"url": url, "label": obj[COLLECTIONS[kind].label],
                                   "title": COLLECTIONS[kind].title}
    return [items[k, pk] for k, pk in recent if (k, pk) in items]
