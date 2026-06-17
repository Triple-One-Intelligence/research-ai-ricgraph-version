# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import json
import logging
import time
from typing import AsyncIterator

import httpx
from fastapi.responses import StreamingResponse

from app.config import settings
from app.schemas.ai import LLMPayload

log = logging.getLogger(__name__)

# Ceiling on acceptable time-to-first-token for a pipeline response. Anything above this
# is a user-visible stall; logged as a warning so the SLO breach is visible in ops logs
# without needing a separate metric system. Exposed as a module constant so tests and
# tuning PRs can reference it by name.
TFFT_BUDGET_MS = 20_000


async def iter_sse_payloads(stream: StreamingResponse) -> AsyncIterator[str]:
    """Yield `data:` payloads from an SSE StreamingResponse body iterator."""
    body_iterator = stream.body_iterator
    buffer = ""

    async for chunk in body_iterator:
        text = chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk
        buffer += text

        while "\n\n" in buffer:
            event, buffer = buffer.split("\n\n", 1)
            for line in event.splitlines():
                if line.startswith("data: "):
                    yield line[6:]

    if buffer.startswith("data: "):
        yield buffer[6:]


def stream_llm_response(
    client: httpx.AsyncClient,
    payload: LLMPayload,
    initial_event: dict | None = None,
    sources_event: list[dict] | None = None,
    entity_mentions_event: list[dict] | None = None,
    request_start: float | None = None,
) -> StreamingResponse:
    """Stream the Ollama ``/api/chat`` response to the browser using Server-Sent Events.

    SSE wire format: each event is a ``data: `` line terminated by two newlines; ``[DONE]``
    is the sentinel that tells the client the stream has ended.

    ``X-Accel-Buffering: no`` prevents Nginx/Caddy from accumulating the stream before
    forwarding — without it the client receives nothing until the full response is buffered.

    The stream timeout (``settings.STREAM_TIMEOUT``) covers the full stream duration, not
    just TFFT, because long-form pipeline responses can take over a minute.

    When ``initial_event`` is provided it is emitted as a ``debug`` SSE frame before tokens.
    The frontend reads this to populate its debug panel while still consuming the subsequent
    token events from the same stream.

    When ``sources_event`` is provided it is emitted as a ``sources`` SSE frame before tokens.
    The frontend uses this to render the references box even when the LLM forgets to append a
    trailing ``**Sources**`` block. Each entry is a dict with ``n`` (1-based citation index)
    and at minimum a ``title``.

    When ``entity_mentions_event`` is provided it is emitted as ``entity_mentions`` before
    tokens so the UI can turn ranked person names into in-app links without debug mode.

    When ``request_start`` (a ``time.perf_counter()`` snapshot at handler entry) is provided,
    the first token triggers a TFFT measurement emitted via ``rag_timing`` when
    ``settings.RAG_TIMING`` is on, and always logs a warning when ``TFFT_BUDGET_MS`` is
    exceeded — the SLO breach log is unconditional so ops sees stalls even when profiling is off.
    """
    url = f"{settings.AI_SERVICE_URL}/api/chat"

    async def generate():
        if initial_event is not None:
            yield f"data: {json.dumps({'debug': initial_event})}\n\n"
        if sources_event:
            yield f"data: {json.dumps({'sources': sources_event})}\n\n"
        if entity_mentions_event:
            yield f"data: {json.dumps({'entity_mentions': entity_mentions_event})}\n\n"
        # Tracks whether we've already stamped TFFT for this stream. Set exactly once so
        # slow mid-stream pauses don't retrigger the measurement.
        tfft_captured = False
        try:
            async with client.stream("POST", url, json=payload, timeout=settings.STREAM_TIMEOUT) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        # Malformed lines are silently skipped — they should not occur
                        # in normal Ollama output but the stream must not crash if they do.
                        continue
                    token = chunk.get("message", {}).get("content", "")
                    if token:
                        if not tfft_captured and request_start is not None:
                            tfft_ms = (time.perf_counter() - request_start) * 1000.0
                            tfft_captured = True
                            if settings.RAG_TIMING:
                                log.info("rag_timing phase=pipeline tfft_ms=%.1f", tfft_ms)
                            if tfft_ms > TFFT_BUDGET_MS:
                                log.warning(
                                    "TFFT budget exceeded: %.0f ms > %d ms — chat model likely cold-loading",
                                    tfft_ms, TFFT_BUDGET_MS,
                                )
                        yield f"data: {json.dumps({'token': token})}\n\n"
                    if chunk.get("done"):
                        yield "data: [DONE]\n\n"
        except (httpx.RequestError, httpx.HTTPStatusError) as e:
            # Surface the error to the client as a structured SSE event so the frontend
            # can display a meaningful message rather than a silent connection drop.
            log.exception("LLM request failed: %s", e)
            yield f"data: {json.dumps({'error': 'AI service unavailable'})}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
