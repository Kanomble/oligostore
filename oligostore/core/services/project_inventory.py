"""Inventory membership never grants read access to a record."""
from django.db.models import BooleanField, Case, DateTimeField, F, Q, Value, When
from django.db.models.functions import Cast

from ..models import WorkspaceEvent
from .listing import apply_search
from .workspace import COLLECTIONS, link, records


def membership(project, kind):
    return getattr(project, COLLECTIONS[kind].relation)


def project_primers(project, user):
    pairs = records(user, "pair").filter(projects=project)
    return records(user, "primer").filter(
        Q(direct_projects=project) | Q(as_forward_primer__in=pairs) | Q(as_reverse_primer__in=pairs)
    )


def project_inventory(user, project, filters):
    adding = filters.get("mode") == "add"
    counts, sections = {}, []
    for kind, spec in COLLECTIONS.items():
        if not spec.relation:
            continue
        direct = membership(project, kind).values("pk")
        available = records(user, kind)
        attached = (project_primers(project, user) if kind == "primer"
                    else available.filter(pk__in=direct))
        counts[kind] = {"title": spec.title, "total": attached.count()}
        if filters.get("kind") and filters["kind"] != kind:
            continue
        qs = available.exclude(pk__in=direct) if adding else attached
        fields = [spec.label]
        if kind in ("pair", "file", "construct"):
            fields.append("description")
        if kind == "product":
            fields.append("record_id")
        qs = apply_search(qs, filters.get("q", ""), fields)
        owner = "uploaded_by" if kind == "file" else "creator"
        related = Case(When(pk__in=direct, then=False), default=True, output_field=BooleanField())
        sections.append(qs.order_by().values(
            target=F("pk"), kind=Value(kind), label=F(spec.label), owner=F(owner + "__username"),
            timestamp=F(spec.date) if spec.date else Cast(Value(None), DateTimeField()),
            indirect=related if kind == "primer" and not adding else Value(False),
        ))
    if not sections:
        return counts, []
    order = {"latest": F("timestamp").desc(nulls_last=True), "name": "label", "type": "kind", "owner": "owner",
             "name_desc": "-label"}.get(filters.get("order"), "label")
    return counts, sections[0].union(*sections[1:]).order_by(order, "kind", "target")


def project_events(user, project=None):
    allowed = Q()
    for kind, spec in COLLECTIONS.items():
        if spec.relation:
            allowed |= Q(kind=kind, target_id__in=records(user, kind))
    projects = records(user, "project")
    if project:
        projects = projects.filter(pk=project.pk)
    events = WorkspaceEvent.objects.filter(allowed, project__in=projects).select_related("actor", "project")
    return [dict(event=event, url=link(event.kind, event.target_id)) for event in events[:15]]
