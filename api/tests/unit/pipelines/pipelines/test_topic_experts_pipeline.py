# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``TopicExpertsPipeline`` SSE framing (sources, entity_mentions, token; no topic_experts)."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.pipelines.base import PipelineRunState
from app.pipelines.pipelines.topic_experts import TopicExpertsPipeline
from app.schemas.ai import EntityRef, PipelineRequest


@pytest.mark.asyncio
async def test_topic_experts_happy_path_with_experts_found():
    """When vector returns DOIs and edges resolve, stream includes sources and entity_mentions."""
    connections = MagicMock()
    connections.get_org_publications.return_value = [
        {"doi": "10.1/seed", "title": "Seed Paper", "year": 2023, "category": "article", "versions": None},
    ]

    publications = MagicMock()
    publications.find_org_topic_expert_edges.return_value = [
        {"author_id": "auth-1", "doi": "10.1/hit", "title": "Expert Paper", "score": 0.92},
    ]
    publications.find_display_names_batch.return_value = {
        "auth-1": "Expert, E.",
    }

    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(
        return_value=[
            {"doi": "10.1/hit", "title": "Expert Paper", "year": 2022,
             "category": "article", "abstract": "About quantum.", "score": 0.92},
        ]
    )

    pipeline = TopicExpertsPipeline(connections, publications, ai)
    req = PipelineRequest(
        entity=EntityRef(id="org-1", type="organization", label="Lab"),
        language="en",
        topic="quantum computing",
    )
    state = PipelineRunState(request_start=0.0)
    resp = await pipeline.run(req, state)
    body = ""
    async for chunk in resp.body_iterator:
        body += chunk.decode("utf-8") if isinstance(chunk, (bytes, bytearray)) else chunk

    assert "topic_experts" not in body
    sources_line = [ln for ln in body.split("\n") if '"sources":' in ln and ln.startswith("data: ")][0]
    sources_payload = json.loads(sources_line[6:])
    assert len(sources_payload["sources"]) >= 1
    assert sources_payload["sources"][0]["doi"] == "10.1/hit"

    mentions_line = [ln for ln in body.split("\n") if '"entity_mentions":' in ln and ln.startswith("data: ")][0]
    mentions_payload = json.loads(mentions_line[6:])
    assert len(mentions_payload["entity_mentions"]) == 1
    assert mentions_payload["entity_mentions"][0]["id"] == "auth-1"
    assert mentions_payload["entity_mentions"][0]["type"] == "person"
    assert mentions_payload["entity_mentions"][0]["label"] == "Expert, E."

    token_line = [ln for ln in body.split("\n") if '"token":' in ln and ln.startswith("data: ")][0]
    token_payload = json.loads(token_line[6:])
    assert "Expert, E." in token_payload["token"]
    assert "[DONE]" in body


@pytest.mark.asyncio
async def test_topic_experts_stream_emits_sources_entity_mentions_token_then_done():
    """When vector returns no DOIs, stream still sends sources, mentions, prose token, and [DONE]."""
    connections = MagicMock()
    connections.get_org_publications.return_value = []

    publications = MagicMock()

    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=[])

    pipeline = TopicExpertsPipeline(connections, publications, ai)
    req = PipelineRequest(
        entity=EntityRef(id="org-1", type="organization", label="Lab"),
        language="en",
        topic="  quantum  ",
    )
    state = PipelineRunState(request_start=0.0)
    resp = await pipeline.run(req, state)
    body = ""
    async for chunk in resp.body_iterator:
        body += chunk.decode("utf-8") if isinstance(chunk, (bytes, bytearray)) else chunk
    assert "topic_experts" not in body
    assert '"sources": []' in body
    assert '"entity_mentions": []' in body
    assert "[DONE]" in body
    token_line = [ln for ln in body.split("\n") if '"token":' in ln and ln.startswith("data: ")][0]
    token_payload = json.loads(token_line[6:])
    assert "topic" in token_payload["token"].lower() or "publications" in token_payload["token"].lower()


@pytest.mark.asyncio
async def test_preprocessed_topic_passed_to_similar_publications():
    connections = MagicMock()
    connections.get_org_publications.return_value = []

    publications = MagicMock()
    publications.find_org_topic_expert_edges.return_value = []
    publications.find_display_names_batch.return_value = {}

    ai = MagicMock()
    ai.get_similar_publications = AsyncMock(return_value=[])

    pipeline = TopicExpertsPipeline(connections, publications, ai)
    req = PipelineRequest(
        entity=EntityRef(id="org-1", type="organization", label="Lab"),
        language="en",
        topic="  Machine-Learning  ",
    )
    await pipeline.run(req, PipelineRunState(request_start=0.0))

    assert ai.get_similar_publications.call_args.args[0] == "Machine-Learning"
