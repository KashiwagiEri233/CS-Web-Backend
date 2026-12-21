"""Bounded async SSE data reader. The caller owns the connection."""

from typing import AsyncIterable, AsyncIterator, Optional

__version__ = "0.1.0"
MAX_EVENT_BYTES = 1_048_576
_CR, _LF = 13, 10


class SSELimitError(ValueError):
    """An event exceeded the configured byte budget before dispatch."""


async def iter_sse_data(
    chunks: AsyncIterable[bytes],
    *,
    max_bytes: int = MAX_EVENT_BYTES,
    flush_last: bool = False,
) -> AsyncIterator[str]:
    """Yield data fields joined with LF. Count all field bytes, excluding CR/LF.

    A blank line dispatches an event. Only opt into flush_last for providers
    that close the stream directly after the final payload.
    """
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    line = bytearray()
    data = bytearray()
    first = True
    skip_lf = False
    size = 0

    def finish_line() -> Optional[str]:
        nonlocal first, size
        if first:
            first = False
            if line.startswith(b"\xef\xbb\xbf"):
                del line[:3]
        if not line:
            size = 0
            if data:
                # Each field contributes one LF, even an empty data field.
                data.pop()
                payload = data.decode("utf-8", "replace")
                data.clear()
                return payload
        elif line == b"data" or line.startswith(b"data:"):
            start = 6 if line.startswith(b"data: ") else 5
            data.extend(line[start:])
            data.append(_LF)
        line.clear()
        return None

    async for chunk in chunks:
        for byte in chunk:
            if skip_lf:
                skip_lf = False
                if byte == _LF:
                    continue
            if byte in (_LF, _CR):
                skip_lf = byte == _CR
                payload = finish_line()
                if payload is not None:
                    yield payload
            else:
                size += 1
                if size > max_bytes:
                    raise SSELimitError("sse_event_too_large")
                line.append(byte)
    if flush_last:
        if line:
            finish_line()
        payload = finish_line()
        if payload is not None:
            yield payload
