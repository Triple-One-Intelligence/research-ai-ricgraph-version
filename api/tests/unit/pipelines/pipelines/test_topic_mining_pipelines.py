# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""End-to-end tests for the topic-mining pipelines."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.config import settings
from app.pipelines.base import PipelineRunState
from app.pipelines.topic_mining_runner import clear_topic_mining_result_cache
from app.pipelines.pipelines.output_matching import OutputMatchingOnSubjectPipeline
from app.pipelines.pipelines.top_external_on_subject import (
    TopExternalCollaborationsOnSubjectPipeline,
)
from app.pipelines.pipelines.top_topics import TopResearchTopicsPipeline
from app.schemas.ai import PipelineRequest
from tests.unit.pipelines.conftest import make_entity


class TestOutputMatchingOnSubjectPipeline:
    @pytest.mark.asyncio
    async def test_filters_and_includes_matched_publications(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/match", "title": "ML Paper", "year": 2023, "category": "article", "versions": None},
            {"doi": "10.1/other", "title": "Chess", "year": 2022, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/match", "title": "ML Paper", "year": 2023,
                 "category": "article", "abstract": "About ML.", "score": 0.9},
            ]
        )
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/match": "About ML.",
        }
        pipeline = OutputMatchingOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="ml"),
            state,
        )
        assert "ML Paper" in prompt
        assert "Chess" not in prompt
        # Topic-as-query clause is appended.
        assert "Focus specifically on the topic" in prompt

    @pytest.mark.asyncio
    async def test_zero_vector_hits_produces_no_matching_notice(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        """Topic provided but vector search returns zero hits: pipeline shows fallback notice."""
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "Unrelated Work", "year": 2022, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(return_value=[])
        pipeline = OutputMatchingOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="quantum"),
            state,
        )
        assert "No publications found." in prompt

    @pytest.mark.asyncio
    async def test_empty_topic_short_circuits(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        pipeline = OutputMatchingOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic=None),
            state,
        )
        assert "No publications found." in prompt
        # No vector retrieval when topic is missing.
        mock_ai_service.get_similar_publications.assert_not_called()


class TestTopResearchTopicsPipeline:
    @pytest.mark.asyncio
    async def test_below_threshold_uses_abstracts_and_topic_mining(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # 3 publications < threshold ⇒ abstracts included; T1/T2 produce ranked topics.
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"Paper {i}", "year": 2020, "category": "article", "versions": None}
            for i in range(3)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            f"10.1/{i}": f"Abstract {i}." for i in range(3)
        }
        mock_ai_service.complete_chat = AsyncMock(
            return_value=(
                '[{"doc": 1, "topics": ["biology"]}, '
                '{"doc": 2, "topics": ["biology"]}, '
                '{"doc": 3, "topics": ["chemistry"]}]'
            )
        )

        def _embed(text: str) -> list[float]:
            if "bio" in text.lower():
                return [1.0, 0.0]
            return [0.0, 1.0]

        mock_ai_service.embed = AsyncMock(side_effect=_embed)

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        assert "Research topics (pre-computed" in prompt
        assert "**biology**" in prompt
        assert "2 publications" not in prompt
        assert 'examples: "Paper 0"' in prompt
        assert state.debug["evidence_mode"] == "titles_and_abstracts"
        assert state.debug["topic_mining_pool_count"] == 3
        assert state.debug["retrieval_strategy"] == "graph_first_topic_mining"
        assert len(state.sources) == 3
        assert state.sources[0]["doi"] == "10.1/0"

    @pytest.mark.asyncio
    async def test_above_threshold_uses_titles_only(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # 101 publications > threshold (100) ⇒ titles_only mode.
        mock_connections.get_person_publications.return_value = [
            {"doi": f"10.1/{i}", "title": f"Paper {i}", "year": 2020, "category": "article", "versions": None}
            for i in range(101)
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {}
        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"), state
        )
        assert state.debug["evidence_mode"] == "titles_only"

    @pytest.mark.asyncio
    async def test_identical_ranked_lines_on_repeated_runs(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        # LLM topic extraction must be deterministic across repeated runs on the same input.
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "ML Paper", "year": 2020, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "NLP Paper", "year": 2021, "category": "article", "versions": None},
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/a": "About ML.",
            "10.1/b": "About NLP.",
        }
        mock_ai_service.complete_chat = AsyncMock(
            return_value=(
                '[{"doc": 1, "topics": ["machine learning"]}, '
                '{"doc": 2, "topics": ["natural language processing"]}]'
            )
        )
        mock_ai_service.embed = AsyncMock(
            side_effect=lambda text: [1.0, 0.0] if "machine" in text.lower() else [0.0, 1.0]
        )
        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompts = []
        for _ in range(2):
            state = PipelineRunState()
            prompts.append(
                await pipeline.build_user_prompt(
                    PipelineRequest(entity=make_entity("person"), language="en"), state
                )
            )
        assert prompts[0] == prompts[1]
        assert TopResearchTopicsPipeline.kind == "ranked_list"

    @pytest.mark.asyncio
    async def test_organization_uses_org_fetch_limit_and_sampling(
        self, mock_connections, mock_publications_repo, mock_ai_service, monkeypatch
    ):
        await clear_topic_mining_result_cache()
        monkeypatch.setattr(settings, "TOPIC_MINING_ORG_FETCH_LIMIT", 500)
        monkeypatch.setattr(settings, "TOPIC_MINING_ORG_POOL_LIMIT", 100)
        monkeypatch.setattr(settings, "TOPIC_MINING_ORG_YEAR_BUCKETS", 4)

        mock_connections.get_org_publications.return_value = [
            {
                "doi": f"10.1/org-{i}",
                "title": f"Org Paper {i}",
                "year": 2000 + (i % 20),
                "category": "article",
                "versions": None,
            }
            for i in range(150)
        ]
        mock_ai_service.complete_chat = AsyncMock(
            return_value='[{"doc": 1, "topics": ["biology"]}]'
        )
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en"),
            state,
        )

        call_kwargs = mock_connections.get_org_publications.call_args.kwargs
        assert call_kwargs["limit"] == 500
        assert state.debug["topic_mining_sampled"] is True
        assert state.debug["topic_mining_sample_pool_count"] == 100
        assert state.debug["topic_mining_original_pool_count"] == 150
        assert state.debug["topic_mining_pool_count"] == 100
        mock_connections.get_person_publications.assert_not_called()

    @pytest.mark.asyncio
    async def test_person_still_uses_full_publication_pool_limit(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        from app.pipelines.constants import PUBLICATION_POOL_LIMIT

        await clear_topic_mining_result_cache()
        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1/person",
                "title": "Person Paper",
                "year": 2020,
                "category": "article",
                "versions": None,
            }
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/person": "Abstract.",
        }
        mock_ai_service.complete_chat = AsyncMock(
            return_value='[{"doc": 1, "topics": ["biology"]}]'
        )
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en"),
            state,
        )

        call_kwargs = mock_connections.get_person_publications.call_args.kwargs
        assert call_kwargs["limit"] == PUBLICATION_POOL_LIMIT
        assert state.debug.get("topic_mining_sampled") is False
        mock_connections.get_org_publications.assert_not_called()

    @pytest.mark.asyncio
    async def test_result_cache_skips_second_t1_run(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        await clear_topic_mining_result_cache()
        mock_connections.get_person_publications.return_value = [
            {
                "doi": "10.1/cache",
                "title": "Cached Paper",
                "year": 2020,
                "category": "article",
                "versions": None,
            }
        ]
        mock_publications_repo.find_abstracts_by_doi.return_value = {
            "10.1/cache": "Abstract.",
        }
        mock_ai_service.complete_chat = AsyncMock(
            return_value='[{"doc": 1, "topics": ["biology"]}]'
        )
        mock_ai_service.embed = AsyncMock(return_value=[1.0, 0.0])

        pipeline = TopResearchTopicsPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        request = PipelineRequest(entity=make_entity("person"), language="en")

        state_one = PipelineRunState()
        await pipeline.build_user_prompt(request, state_one)
        state_two = PipelineRunState()
        await pipeline.build_user_prompt(request, state_two)

        assert mock_ai_service.complete_chat.await_count == 1
        assert state_two.debug["topic_mining_result_cache_hit"] is True


class TestTopExternalCollaborationsOnSubjectPipeline:
    @pytest.mark.asyncio
    async def test_empty_topic_returns_fallback(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        pipeline = TopExternalCollaborationsOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en", topic=None),
            state,
        )
        assert "No external collaborators" in prompt

    @pytest.mark.asyncio
    async def test_with_topic_builds_proxy_ranked_list(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_person_publications.return_value = [
            {"doi": "10.1/a", "title": "ML Paper", "year": 2020, "category": "article", "versions": None},
            {"doi": "10.1/b", "title": "Other ML", "year": 2021, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {"doi": "10.1/a", "title": "ML Paper", "year": 2020,
                 "category": "article", "abstract": "", "score": 0.9},
                {"doi": "10.1/b", "title": "Other ML", "year": 2021,
                 "category": "article", "abstract": "", "score": 0.85},
            ]
        )
        pipeline = TopExternalCollaborationsOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        state = PipelineRunState()
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("person"), language="en", topic="ml"),
            state,
        )
        # The placeholder aggregation should still produce a ranked entry.
        assert "**ML Paper**" in prompt or "**Other ML**" in prompt

    @pytest.mark.asyncio
    async def test_organization_entity_uses_org_publications(
        self, mock_connections, mock_publications_repo, mock_ai_service
    ):
        mock_connections.get_org_publications.return_value = [
            {"doi": "10.1/o", "title": "Org ML Paper", "year": 2023, "category": "article", "versions": None},
        ]
        mock_ai_service.get_similar_publications = AsyncMock(
            return_value=[
                {
                    "doi": "10.1/o",
                    "title": "Org ML Paper",
                    "year": 2023,
                    "category": "article",
                    "abstract": "",
                    "score": 0.88,
                }
            ]
        )
        pipeline = TopExternalCollaborationsOnSubjectPipeline(
            mock_connections, mock_publications_repo, mock_ai_service
        )
        prompt = await pipeline.build_user_prompt(
            PipelineRequest(entity=make_entity("organization"), language="en", topic="ml"),
            PipelineRunState(),
        )
        assert "Org ML Paper" in prompt
        mock_connections.get_org_publications.assert_called_once()
        mock_connections.get_person_publications.assert_not_called()
