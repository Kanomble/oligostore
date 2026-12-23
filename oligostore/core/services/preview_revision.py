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
