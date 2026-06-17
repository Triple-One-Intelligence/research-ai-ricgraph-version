# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""F-series steps (F1–F3): choose prompts and model options, then stream the answer.

F1 picks synthesis vs ranked-list system text. F2 copies per-pipeline temperature
and related knobs. F3 opens the streaming connection and emits tokens (plus optional
summary phase) in the shape the frontend already expects.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.responses import StreamingResponse

from app.pipelines.base import PipelineKind, PipelineStep, SyncPipelineStep
from app.pipelines.constants import SUMMARY_MAX_TOKENS
from app.prompts import (
    PIPELINE_LLM_OPTS,
    SUMMARY_SYSTEM_PROMPT_DEFAULT,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_RANKED,
    PipelineName,
)
from app.services.ai import AIService, build_llm_payload
from app.utils.streaming import iter_sse_payloads

class SelectSystemPromptForPipelineKind(SyncPipelineStep):
    """F1 — selectSystemPromptForPipelineKind.

    Returns the appropriate system prompt: the full `SYSTEM_PROMPT` (with
    citation rules and document blocks) for synthesis pipelines, or the lean
    `SYSTEM_PROMPT_RANKED` for ranked-list pipelines.
    """

    code = "F1"
    name = "selectSystemPromptForPipelineKind"

    def _run(self, pipeline_kind: PipelineKind) -> str:
        """Return the system prompt for the given pipeline kind.

        Args:
            pipeline_kind: ``"synthesis"`` for narrative pipelines, ``"ranked_list"`` for list pipelines.

        Returns:
            The appropriate system prompt string.

        Raises:
            ValueError: If ``pipeline_kind`` is not recognized.
        """
        if pipeline_kind == "synthesis":
            return SYSTEM_PROMPT
        if pipeline_kind == "ranked_list":
            return SYSTEM_PROMPT_RANKED
        raise ValueError(f"Unknown pipeline kind: {pipeline_kind!r}")


class SelectLlmSamplingOptions(SyncPipelineStep):
    """F2 — selectLlmSamplingOptions.

    Looks up the per-pipeline `LLMOptions` preset from `PIPELINE_LLM_OPTS`.
    Returns an independent dict each time so callers may safely mutate it.
    """

    code = "F2"
    name = "selectLlmSamplingOptions"

    def _run(self, pipeline_name: PipelineName) -> dict[str, Any]:
        """Return a copy of the LLM sampling options for the given pipeline.

        Args:
            pipeline_name: The pipeline identifier to look up in ``PIPELINE_LLM_OPTS``.

        Returns:
            Independent dict copy of the sampling options (temperature, top_k, etc.).
        """
        return dict(PIPELINE_LLM_OPTS[pipeline_name])


class StreamTwoPhaseLlmResponse(PipelineStep):
    """F3 — streamTwoPhaseLlmResponse.

    Streams the full pipeline answer first; once the model is done, optionally
    streams a short preview (Markdown bullets) in the same language. Preserves the
    exact SSE framing of the historical two-phase streamer so the frontend contract stays stable.
    The second phase is gated by the per-call `include_summary` flag. When it
    is False, the step emits the full answer only — no `phase_change` frame
    and no summary tokens — which keeps the frontend's summary box hidden. 
    Callers resolve the flag from
    `PIPELINE_INCLUDE_SUMMARY` so each pipeline can opt in or out in code.
    Optional `summary_system_prompt` selects the phase-2 system instructions
    (e.g. narrative vs default takeaway bullets); when omitted, the default bullet prompt applies.
    """

    code = "F3"
    name = "streamTwoPhaseLlmResponse"

    def __init__(self, ai: AIService):
        self.ai = ai

    async def run(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        language: str = "en",
        llm_options: dict[str, Any] | None = None,
        initial_event: dict | None = None,
        sources_event: list[dict] | None = None,
        entity_mentions_event: list[dict] | None = None,
        request_start: float | None = None,
        include_summary: bool = True,
        summary_system_prompt: str | None = None,
    ) -> StreamingResponse:
        """Stream the two-phase LLM response: full answer then optional bullet summary.

        Phase 1 streams token events; phase 2 emits a ``phase_change`` frame followed by
        summary bullet tokens. When ``include_summary`` is False the step emits the full
        answer only — no ``phase_change`` frame, keeping the frontend summary box hidden.

        Args:
            system_prompt: The LLM system message (from F1).
            user_prompt: The assembled user message (from E1).
            language: Reserved for future language-tagged summaries; currently unused.
            llm_options: Per-pipeline sampling options dict (from F2).
            initial_event: Optional debug dict emitted as a ``debug`` SSE frame first.
            sources_event: Optional source list emitted as a ``sources`` SSE frame.
            entity_mentions_event: Optional entity list emitted as ``entity_mentions``.
            request_start: ``time.perf_counter()`` snapshot for TFFT measurement.
            include_summary: If False, skips the second phase entirely.
            summary_system_prompt: System prompt for the second phase; defaults to the
                takeaway-bullet prompt when omitted.

        Returns:
            StreamingResponse that emits SSE token events for both phases.
        """
        del language

        # Phase-2 system text: callers pass pipeline-specific text from `summary_system_prompt_for`;
        # tests and ad-hoc callers omit it and get the default takeaway-bullet prompt.
        phase2_system = (
            summary_system_prompt
            if summary_system_prompt is not None
            else SUMMARY_SYSTEM_PROMPT_DEFAULT
        )

        ai = self.ai
        first_payload = build_llm_payload(
            system_prompt, user_prompt, extra_options=llm_options
        )

        async def generate():
            # --- Phase 1: full answer ---------------------------------------
            # Tokens are only collected when phase 2 will actually run; for
            # summary-disabled pipelines we avoid the extra string buffer.
            full_tokens: list[str] = []
            full_stream = ai.streaming_chat(
                first_payload,
                initial_event=initial_event,
                sources_event=sources_event,
                entity_mentions_event=entity_mentions_event,
                request_start=request_start,
            )
            async for payload in iter_sse_payloads(full_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    # Malformed lines shouldn't happen but must not kill the stream.
                    continue
                if data.get("error"):
                    # Surface the error frame, then close cleanly so the client
                    # receives a single, observable [DONE] sentinel.
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                token = data.get("token")
                if token:
                    if include_summary:
                        full_tokens.append(token)
                    yield f"data: {json.dumps({'token': token})}\n\n"
                else:
                    # Pass-through for non-token payloads (e.g. debug, sources).
                    yield f"data: {json.dumps(data)}\n\n"

            # Short-circuit when the caller opted out of the bullet summary —
            # no phase change frame so the frontend keeps `phase === 'full'`
            # and never renders the summary box.
            if not include_summary:
                yield "data: [DONE]\n\n"
                return

            yield f"data: {json.dumps({'phase_change': True})}\n\n"

            # --- Phase 2: bullet summary ------------------------------------
            summary_stream = ai.streaming_chat(
                build_llm_payload(
                    phase2_system,
                    "".join(full_tokens),
                    num_predict=SUMMARY_MAX_TOKENS,
                )
            )
            async for payload in iter_sse_payloads(summary_stream):
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if data.get("error"):
                    yield f"data: {json.dumps(data)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                token = data.get("token")
                if token:
                    yield f"data: {json.dumps({'token': token})}\n\n"

            yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
