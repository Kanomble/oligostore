"""Direct stored links only. Every endpoint in a graph needs its own grant."""
from django.db.models import Q

from .workspace import COLLECTIONS, entry, inventory


def neighbors(user, kind, obj):
    groups = []

    def add(title, target, condition):
        qs = inventory(user, target).filter(condition).order_by("pk")
        nodes = [entry(target, row) for row in qs[:51]]
        if nodes:
            groups.append({"title": title, "nodes": nodes[:50], "truncated": len(nodes) > 50})

    if kind == "project":
        for key, spec in COLLECTIONS.items():
            if spec.relation:
                add(spec.title, key, Q(pk__in=getattr(obj, spec.relation).all()))
        return groups
    add("Member of", "project", Q(**{COLLECTIONS[kind].relation: obj}))
    if kind in ("pair", "product"):
        for role in ("forward", "reverse"):
            pk = getattr(obj, f"{role}_primer_id")
            if pk:
                add(role.capitalize() + " primer", "primer", Q(pk=pk))
    if kind == "primer":
        related = Q(forward_primer=obj) | Q(reverse_primer=obj)
        add("Used by pair", "pair", related)
        add("Used by product", "product", related)
        add("Linked feature", "file", Q(user_features__primer=obj))
    if kind == "file":
        add("Linked primer", "primer", Q(sequence_features__sequence_file=obj))
        add("Source of product", "product", Q(sequence_file=obj))
        add("Source of construct", "construct", Q(vector_sequence_file=obj) | Q(insert_sequence_file=obj))
    if kind == "product":
        add("Source file", "file", Q(pk=obj.sequence_file_id))
        add("Source of construct", "construct", Q(vector_pcr_product=obj) | Q(insert_pcr_product=obj))
    if kind == "construct":
        for role in ("vector", "insert"):
            for fk, target in (("sequence_file", "file"), ("pcr_product", "product")):
                pk = getattr(obj, f"{role}_{fk}_id")
                if pk:
                    add(role.capitalize() + " source", target, Q(pk=pk))
    return groups
