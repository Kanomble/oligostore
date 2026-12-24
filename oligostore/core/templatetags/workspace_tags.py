from django import template

from ..services.workspace import COLLECTIONS, recent_records, records

register = template.Library()


@register.inclusion_tag("core/partials/workspace_nav.html")
def workspace_nav(request):
    current = request.resolver_match.url_name
    active = {
        "workspace_file": "sequencefile_list", "project_dashboard": "project_list",
        "cloning_construct_detail": "cloning_construct_list", "pcrproduct_detail": "pcrproduct_list",
    }.get(current, current)
    if current == "workspace_record":
        active = COLLECTIONS[request.resolver_match.kwargs["kind"]].listing
    return {
        "active": active, "collections": COLLECTIONS.items(),
        "projects": records(request.user, "project").only("name").order_by("name", "pk")[:6],
        "recent": recent_records(request),
    }
