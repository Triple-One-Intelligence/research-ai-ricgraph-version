# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""HTTP route that runs one named pipeline and returns an event-stream response.

Looks up the pipeline object from the registry, attaches timing + debug storage,
then delegates to ``Pipeline.run``.
"""

import logging
import time

from fastapi import APIRouter, HTTPException, Request

from app.dependencies import ConnectionsRepoDep, PublicationsRepoDep
from app.pipelines.base import PipelineRunState
from app.pipelines.registry import build_registry
from app.prompts import PipelineName
from app.schemas.ai import PipelineRequest
from app.services.pipeline_instrumentation import (
    AIServiceDep,
    reset_debug_sink,
    set_debug_sink,
)

log = logging.getLogger(__name__)
router = APIRouter()


def _pipeline_registry(
    request: Request,
    connections: ConnectionsRepoDep,
    publications: PublicationsRepoDep,
    ai: AIServiceDep,
):
    """Return the pipeline registry, preferring the app-lifespan cache when safe.

    When ``dependency_overrides`` is non-empty (typical in tests), always build a
    fresh registry so mocked repositories and ``AIService`` are honoured. In
    production, reuse ``app.state.pipeline_registry`` if ``lifespan`` populated it.
    """
    if request.app.dependency_overrides:
        return build_registry(connections, publications, ai)
    cached = getattr(request.app.state, "pipeline_registry", None)
    if cached is not None:
        return cached
    return build_registry(connections, publications, ai)


async def _run_pipeline(
    request: Request,
    pipeline_type: PipelineName,
    req: PipelineRequest,
    request_start: float,
    connections: ConnectionsRepoDep,
    publications: PublicationsRepoDep,
    ai: AIServiceDep,
):
    """Resolve a ``Pipeline`` instance from the registry and return its streaming response."""
    registry = _pipeline_registry(request, connections, publications, ai)
    try:
        pipeline_obj = registry[pipeline_type]
    except KeyError as exc:
        log.exception("pipeline %s missing from registry: %s", pipeline_type, exc)
        raise HTTPException(status_code=503, detail="Pipeline retrieval failed") from exc
    state = PipelineRunState(request_start=request_start)
    sink_token = set_debug_sink(state.debug)
    try:
        return await pipeline_obj.run(req, state)
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("pipeline run failed for %s", pipeline_type)
        raise HTTPException(status_code=500, detail="Pipeline run failed") from exc
    finally:
        reset_debug_sink(sink_token)


@router.post("/pipeline/{pipeline_type}")
async def pipeline(
    request: Request,
    pipeline_type: PipelineName,
    req: PipelineRequest,
    connections: ConnectionsRepoDep,
    publications: PublicationsRepoDep,
    ai: AIServiceDep,
):
    """Build prompt context and return a streaming two-phase pipeline response.

    Raises:
        HTTPException: 400 for invalid entity/pipeline combinations (e.g. CV or
            topic experts on the wrong entity type, or missing topic); 503 when the
            pipeline registry lookup fails; 500 when the pipeline run fails unexpectedly.
    """
    request_start = time.perf_counter()
    if pipeline_type == "cv" and req.entity.type != "person":
        raise HTTPException(
            status_code=400,
            detail="CV pipeline is only available for person entities",
        )
    if pipeline_type == "topicexperts":
        if req.entity.type != "organization":
            raise HTTPException(
                status_code=400,
                detail="Topic experts pipeline is only available for organization entities",
            )
        if not (req.topic or "").strip():
            raise HTTPException(
                status_code=400,
                detail="Topic experts pipeline requires a non-empty topic",
            )
    return await _run_pipeline(
        request, pipeline_type, req, request_start, connections, publications, ai
    )
