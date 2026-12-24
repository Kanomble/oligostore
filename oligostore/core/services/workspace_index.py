"""Read-only projections of uploads. Never cache grants or local edits."""
from collections import Counter, OrderedDict
from dataclasses import dataclass
from hashlib import sha256
import os
from tempfile import SpooledTemporaryFile
from threading import Lock
from weakref import finalize

from . import workspace_cache
from .file_review import ImportUnavailable, stream_import
from .sequence_records import extract_record_features


# Keep small projections in memory. Larger base strings live in private temporary
# files. Eviction drops the cache's reference, leaving active readers intact.
SPOOL_LIMIT = 64 * 1024
MAX_UPLOADS = 96
MAX_BASES = 512 * 1024 * 1024
MAX_METADATA = 32 * 1024 * 1024
_cache_lock = Lock()
_build_locks = [Lock() for _ in range(16)]


class WindowStore:
    def __init__(self):
        self.stream = SpooledTemporaryFile(max_size=SPOOL_LIMIT)
        self.lock = Lock()
        self.close = finalize(self, self.stream.close)

    def append(self, seq):
        start = self.stream.tell()
        if seq.defined:
            for offset in range(0, len(seq), 1024 * 1024):
                self.stream.write(bytes(seq[offset:offset + 1024 * 1024]))
        return Window(self, start, len(seq), seq.defined)


@dataclass(frozen=True)
class Window:
    store: WindowStore
    offset: int
    length: int
    defined: bool

    def __len__(self):
        return self.length

    def __getitem__(self, region):
        start, stop, step = region.indices(self.length)
        if not self.defined or step != 1:
            raise ValueError("Invalid sequence window.")
        with self.store.lock:
            self.store.stream.seek(self.offset + start)
            return self.store.stream.read(max(0, stop - start)).decode("ascii")


@dataclass(frozen=True)
class Record:
    id: str
    description: str
    annotations: dict
    seq: Window | None
    features: tuple
    feature_count: int
    search_text: str


@dataclass(frozen=True)
class Upload:
    records: tuple
    warnings: int
    checksum: str
    identifiers: Counter
    bases: int
    metadata: int


def _build(stream, file_type, *, search_only=False):
    store = None if search_only else WindowStore()
    metadata = 0

    def collect(parsed):
        nonlocal metadata
        records = []
        for record in parsed:
            features = []
            for feature in extract_record_features(record, include_parts=True):
                feature["search_text"] = f"{feature['label']} {feature['description']}".casefold()
                if search_only:
                    feature = {"label": feature["label"], "search_text": feature["search_text"]}
                features.append(feature)
                metadata += 1024 + len(feature["search_text"]) * 8 + len(feature.get("parts", ())) * 160
            text = f"{record.id} {record.name} {record.description}".casefold()
            annotations = {key: record.annotations[key] for key in ("organism", "topology", "molecule_type")
                           if key in record.annotations}
            metadata += 1024 + len(text) * 8 + len(str(annotations)) * 4
            records.append(Record(
                record.id, record.description, annotations, store.append(record.seq) if store else None,
                tuple(features), len(record.features), text,
            ))
        return tuple(records)

    try:
        records, notices, checksum = stream_import(stream, file_type, collect)
        return Upload(records, notices, checksum, Counter(r.id for r in records),
                      store.stream.tell() if store else 0, metadata)
    except Exception:
        if store:
            store.close()
        raise


def file_identity(stat):
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def reliable_identity(stamp):
    return bool(stamp and os.name == "posix" and stamp[1] and stamp[-1])


def _identity(stream):
    try:
        stat = os.fstat(stream.fileno())
    except (AttributeError, OSError):
        return None
    return file_identity(stat)


def stream_matches(stream, checksum):
    digest = sha256()
    for chunk in stream.chunks():
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest() == checksum


class _IndexCache:
    """LRU with constant-time accounting. Callers hold _cache_lock."""

    def __init__(self):
        self.items = OrderedDict()
        self.bases = self.metadata = 0

    def get(self, key, stamp):
        entry = self.items.get(key)
        if entry is not None and entry[0] == stamp:
            self.items.move_to_end(key)
            return entry[1]
        return None

    def discard(self, key):
        previous = self.items.pop(key, None)
        if previous is not None:
            self.bases -= previous[1].bases
            self.metadata -= previous[1].metadata

    def put(self, key, stamp, item, limit):
        self.discard(key)
        if item.bases > MAX_BASES or item.metadata > MAX_METADATA:
            return
        self.items[key] = (stamp, item)
        self.bases += item.bases
        self.metadata += item.metadata
        while len(self.items) > limit or self.bases > MAX_BASES or self.metadata > MAX_METADATA:
            self.discard(next(iter(self.items)))


_cache = _IndexCache()


def clear_index():
    global _cache
    with _cache_lock:
        _cache = _IndexCache()


def indexed_upload(source, *, verify_bytes=False, search_only=False, force=False):
    """Call only after an access check. Mutations always recheck the full digest."""
    key = (source.pk, source.file.name, source.file_type)
    try:
        with _build_locks[hash(key) % len(_build_locks)], source.file.storage.open(source.file.name, "rb") as stream:
            stamp = _identity(stream)
            with _cache_lock:
                entry = _cache.get(key, stamp)
            if entry is not None and not force:
                # Windows ctime can be a creation time. Never use mtime and size alone.
                if (reliable_identity(stamp) and not verify_bytes) or stream_matches(stream, entry.checksum):
                    return entry
            shared = workspace_cache.cache_key(key, stamp) if not search_only and reliable_identity(stamp) else None
            item = workspace_cache.fetch(shared) if entry is None and not force else None
            if item and verify_bytes and not stream_matches(stream, item.checksum):
                item = None
            built = item is None
            if built:
                item = _build(stream, source.file_type, search_only=search_only)
            if stamp != _identity(stream):
                raise ImportUnavailable("File changed during import. Reload the record.")
            if built and shared:
                workspace_cache.publish(shared, item)
            if not search_only:
                with _cache_lock:
                    _cache.put(key, stamp, item, MAX_UPLOADS)
            return item
    except (OSError, EOFError) as exc:
        raise ImportUnavailable("Unable to read this file. Check its availability and selected format.") from exc
