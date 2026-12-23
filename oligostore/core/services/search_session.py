"""Keep a consistent backend response for the duration of a single request."""

from contextlib import contextmanager
from contextvars import ContextVar
from types import MappingProxyType

from Bio.Restriction import CommOnly
from Bio.Seq import Seq


class SearchUnavailable(RuntimeError):
    code = "search_unavailable"

    def __init__(self):
        super().__init__("The search could not be completed. Please try again.")


_responses = ContextVar("cloning_search_responses", default=None)


@contextmanager
def search_session():
    token = _responses.set({})
    try:
        yield
    finally:
        _responses.reset(token)


def search(sequence):
    cache = _responses.get()
    if cache is not None and sequence in cache:
        return cache[sequence]
    try:
        response = CommOnly.search(Seq(sequence), linear=True)
        # Detach the response from mutable library state before the next call.
        result = MappingProxyType({
            key: tuple(int(value) for value in values)
            for key, values in response.items()
        })
    except Exception as exc:
        raise SearchUnavailable() from exc
    if cache is not None:
        cache[sequence] = result
    return result
