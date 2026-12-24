"""Optional, transient Redis cache for imported viewer data only."""
from collections import Counter
from functools import lru_cache
import hashlib
import hmac
import json

from django.conf import settings
from redis import Redis, RedisError


TTL = 900
MAX_BYTES = 32 * 1024 * 1024
MAX_METADATA = 4 * 1024 * 1024
VERSION = 1


@lru_cache(maxsize=2)
def _client(url):
    return Redis.from_url(url, socket_connect_timeout=0.25, socket_timeout=1)


def cache_key(source_key, stamp):
    if not settings.WORKSPACE_CACHE_URL:
        return None
    database = settings.DATABASES["default"]
    identity = [VERSION, database["HOST"], database["NAME"], str(settings.MEDIA_ROOT), source_key, stamp]
    return "workspace:" + hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _signature(key, payload):
    signer = hmac.new(settings.SECRET_KEY.encode(), key.encode(), "sha256")
    signer.update(payload)
    return signer.digest()


def publish(key, item):
    if not key or not item.records or item.metadata > MAX_METADATA or item.bases > MAX_BYTES:
        return
    try:
        # JSON and raw bytes only. Bind the signature to this exact source and version.
        records = [
            [r.id, r.description, r.annotations, r.seq.offset, r.seq.length, r.seq.defined,
             r.features, r.feature_count, r.search_text] for r in item.records
        ]
        header = json.dumps([item.warnings, item.checksum, item.metadata, records],
                            separators=(",", ":")).encode()
        if len(header) > MAX_METADATA or 36 + len(header) + item.bases > MAX_BYTES:
            return
        store = item.records[0].seq.store
        payload = bytearray(32)
        payload.extend(len(header).to_bytes(4, "big"))
        payload.extend(header)
        with store.lock:
            store.stream.seek(0)
            payload.extend(store.stream.read(item.bases))
        payload[:32] = _signature(key, memoryview(payload)[32:])
        _client(settings.WORKSPACE_CACHE_URL).set(key, memoryview(payload), ex=TTL)
    except (RedisError, OSError, TypeError, ValueError):
        # A cache outage or unsupported metadata must never prevent viewing.
        return


def fetch(key):
    if not key:
        return None
    from .workspace_index import Record, Upload, WindowStore, Window

    try:
        raw = _client(settings.WORKSPACE_CACHE_URL).get(key)
        if not raw or len(raw) > MAX_BYTES or len(raw) < 36:
            return None
        if not hmac.compare_digest(raw[:32], _signature(key, memoryview(raw)[32:])):
            return None
        end = 36 + int.from_bytes(raw[32:36], "big")
        warnings, checksum, metadata, rows = json.loads(raw[36:end])
        store = WindowStore()
        bases = store.stream.write(memoryview(raw)[end:])
        records = tuple(
            Record(identifier, description, annotations, Window(store, offset, length, defined),
                   tuple(features), feature_count, text)
            for identifier, description, annotations, offset, length, defined, features, feature_count, text in rows
        )
        return Upload(records, warnings, checksum, Counter(r.id for r in records), bases, metadata)
    except (RedisError, OSError, TypeError, ValueError):
        return None
