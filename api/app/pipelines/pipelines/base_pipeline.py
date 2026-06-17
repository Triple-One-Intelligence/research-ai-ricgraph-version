# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Default ``Pipeline`` implementation: shared LLM wiring (F1, F2, F3).

Subclasses only implement ``build_user_prompt``. This base class picks the
system prompt, picks sampling options, builds optional debug JSON, and streams the
main answer plus an optional short bullet summary in a second phase.
"""

from __future__ import annotations

from typing import ClassVar

from fastapi.responses import StreamingResponse

from app.config import settings
from app.pipelines.base import Pipeline, PipelineKind, PipelineRunState
from app.pipelines.pipeline_debug import debug_embedding_model_eligible, debug_models_payload
from app.pipelines.steps.f_llm import (
    SelectLlmSamplingOptions,
    SelectSystemPromptForPipelineKind,
    StreamTwoPhaseLlmResponse,
)
from app.prompts import PipelineName, pipeline_includes_summary, summary_system_prompt_for
from app.repositories.connections import ConnectionsRepository
from app.repositories.publications import PublicationsRepository
from app.schemas.ai import PipelineRequest
from app.services.ai import AIService
from app.utils.budget import tokens


class BasePipeline(Pipeline):
    """Most pipelines inherit this: it connects ``build_user_prompt`` to streaming.

    Set ``name`` (which product) and ``kind`` (narrative vs ranked list). Fill
    ``state.sources`` / ``state.debug`` / ``state.entity_mentions`` while building
    the prompt so the SSE frames match what the model sees.
    """

    # Subclasses must override both attributes.
    name: ClassVar[PipelineName]
    kind: ClassVar[PipelineKind]

    def __init__(
        self,
        connections: ConnectionsRepository,
        publications: PublicationsRepository,
        ai: AIService,
    ):
        # Shared repos / service across every step the subclass instantiates.
        # Kept as public attributes so subclasses construct their own step
        # graphs without re-receiving the dependencies in their `__init__`.
        self.connections = connections
        self.publications = publications
        self.ai = ai
        # F-steps are pipeline-agnostic so we hold them on the base for reuse.
        self.system_prompt_step = SelectSystemPromptForPipelineKind()
        self.options_step = SelectLlmSamplingOptions()
        self.stream_step = StreamTwoPhaseLlmResponse(ai)

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        """Assemble the LLM user message for this pipeline.

        Subclasses must override this method. Side effects such as populating
        ``state.sources``, ``state.debug``, and ``state.entity_mentions`` should
        happen here so the SSE frames emitted by ``_stream`` reflect what the model sees.

        Args:
            req: The incoming pipeline request with entity, topic, language, etc.
            state: Mutable run-state object for accumulating sources and debug info.

        Returns:
            Fully assembled user message string to pass to the LLM.
        """
        raise NotImplementedError

    async def _stream(
        self,
        req: PipelineRequest,
        user_prompt: str,
        state: PipelineRunState,
    ) -> StreamingResponse:
        """Wire F1/F2/F3 and return the streaming SSE response.

        Selects the system prompt (F1) and sampling options (F2) for this pipeline,
        then opens the two-phase stream (F3). Sources and debug metadata accumulated
        in ``state`` are packaged into SSE frames before streaming begins.

        Args:
            req: The incoming pipeline request (entity, language, etc.).
            user_prompt: Assembled user message from ``build_user_prompt``.
            state: Run-state object carrying sources, debug keys, and entity mentions.

        Returns:
            StreamingResponse emitting SSE token events for the full answer and optional summary.
        """
        # F1 + F2 are synchronous wrappers but kept awaitable for uniformity.
        system_prompt = await self.system_prompt_step.run(self.kind)
        llm_options = await self.options_step.run(self.name)
        sources_event = self._build_sources_event(state)
        initial_event = self._build_initial_event(req, user_prompt, system_prompt, llm_options, state)
        # The per-pipeline summary toggle lives in `PIPELINE_INCLUDE_SUMMARY`
        # so each prompt can opt the second-phase bullet summary in or out
        # without changing pipeline code — see `app.prompts`.
        include_summary = pipeline_includes_summary(self.name)
        # Phase-2 preview: narrative pipelines use researcher-centric bullets; others use short takeaways.
        summary_prompt = summary_system_prompt_for(self.name, entity_type=req.entity.type)
        # F3 returns immediately; FastAPI drives the async generator inside.
        return await self.stream_step.run(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            language=req.language,
            llm_options=llm_options,
            initial_event=initial_event,
            sources_event=sources_event or None,
            entity_mentions_event=list(state.entity_mentions) if state.entity_mentions else None,
            request_start=state.request_start,
            include_summary=include_summary,
            summary_system_prompt=summary_prompt,
        )

    def _build_sources_event(self, state: PipelineRunState) -> list[dict]:
        """Compose the `sources` SSE payload from `state.sources`.

        Numbering matches the `Document [N]` index a pipeline produced when it
        rendered the user prompt — the LLM cites those indices inline, and the
        frontend uses this list to resolve them.
        """
        return [
            {
                "n": i + 1,
                "title": (src.get("title") or "").strip() or None,
                "doi": src.get("doi"),
                "year": src.get("year"),
            }
            for i, src in enumerate(state.sources)
        ]

    def _build_initial_event(
        self,
        req: PipelineRequest,
        user_prompt: str,
        system_prompt: str,
        llm_options: dict,
        state: PipelineRunState,
    ) -> dict | None:
        """Compose the optional `debug` SSE payload when PIPELINE_DEBUG is on."""
        if not settings.PIPELINE_DEBUG:
            return None
        # Pull state.debug keys the legacy debug panel knows about.
        hyde_used = bool(state.debug.get("hyde_used"))
        embedding_eligible = debug_embedding_model_eligible(state.debug)
        sys_tokens = tokens(system_prompt)
        user_tokens = tokens(user_prompt)
        return {
            **state.debug,
            "prompt_type": str(self.name),
            "language": req.language,
            "user_prompt": user_prompt,
            "system_prompt": system_prompt,
            "models": debug_models_payload(hyde_used=hyde_used, embedding_eligible=embedding_eligible),
            "llm_opts": llm_options,
            "publications_found": len(state.sources),
            "token_counts": {
                "system_prompt": sys_tokens,
                "user_prompt": user_tokens,
                "total_input": sys_tokens + user_tokens,
                "context_window": settings.CHAT_CONTEXT_WINDOW,
                "reply_budget": settings.CHAT_MAX_TOKENS,
            },
        }
