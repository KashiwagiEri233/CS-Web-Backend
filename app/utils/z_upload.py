"""Bound an asynchronous upload read without depending on a web framework."""

from collections.abc import Awaitable, Callable
from io import BytesIO

__version__ = "0.1.0"


class UploadTooLarge(ValueError):
    """The stream contains more than the configured number of bytes."""


async def read_limited(read: Callable[[int], Awaitable[bytes]], limit: int) -> bytes:
    """Read from the current position until EOF, probing at most one byte over limit."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValueError("limit must be a non-negative byte count")

    # A spooled upload usually fits in a single read. Avoid copying that payload.
    first = await read(limit + 1)
    if len(first) > limit:
        raise UploadTooLarge
    if not first:
        return first

    remaining = limit - len(first)
    buffer = None
    while True:
        chunk = await read(remaining + 1)
        if len(chunk) > remaining:
            raise UploadTooLarge
        if not chunk:
            return first if buffer is None else buffer.getvalue()
        if buffer is None:
            buffer = BytesIO()
            buffer.write(first)
        buffer.write(chunk)
        remaining -= len(chunk)
