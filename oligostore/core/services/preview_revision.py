"""Content identities for form choices and reviewed results, independent of display state."""

from hashlib import sha256
import json

from django.core.signing import Signer


def source_revision(asset, choice):
    return {
        "choice": choice,
        "record": asset.record_id,
        "circular": asset.is_circular,
        "sha256": sha256(asset.sequence.encode()).hexdigest(),
    }


def signature(purpose, data):
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return Signer(salt=f"core.preview.{purpose}.v1").signature(payload)


def build_review(preview, genbank):
    sources = []
    for role, asset in (("vector", preview.vector_asset), ("insert", preview.insert_asset)):
        source = asset.sequence_file or asset.pcr_product
        identifier = source.pk if source is not None else asset.template_name
        sources.append({
            "role": role,
            "name": asset.name,
            "fragment": getattr(preview, f"{role}_fragment_index"),
            **source_revision(asset, f"{asset.source_type}:{identifier}"),
        })
    return {
        "version": 2,
        "sources": sources,
        "plan": {
            "strategy": preview.assembly_strategy,
            "left": preview.left_enzyme,
            "right": preview.right_enzyme,
        },
        "result": {
            "length": preview.assembled_length,
            "circular": preview.is_circular,
            "sha256": sha256(preview.assembled_sequence.encode()).hexdigest(),
            "export_sha256": sha256(genbank.encode()).hexdigest(),
        },
    }


def review_token(construct, user):
    return signature("review", [
        user.pk, construct.name, construct.description, construct.validation_messages,
        construct.detail_display_snapshot["snapshot_sha256"],
    ])
