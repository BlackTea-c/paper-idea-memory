# -*- coding: utf-8 -*-
"""SSE (Server-Sent Events) helpers — shared by all streaming routes."""
import json


def sse(event: str, data) -> bytes:
    """Encode a single SSE frame: `event: <name>\\ndata: <json>\\n\\n`."""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Accel-Buffering": "no",
    "Connection": "keep-alive",
}
