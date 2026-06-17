# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.exceptions import AIServiceConnectionError, PublicationsError
from app.config import settings
from app.schemas.ai import EntityRef
from app.services.ai import AIService
from app.services.pipeline_instrumentation import reset_debug_sink, set_debug_sink


def _service():
    return AIService(publications=MagicMock(), http_client=MagicMock())


class TestEntityRefContextText:
    def test_context_text_person(self):
        result = EntityRef(id="p1", type="person", label="John").context_text()
        assert "person" in result
        assert "John" in result

    def test_context_text_organization(self):
        result = EntityRef(id="o1", type="organization", label="UU").context_text()
        assert "organization" in result
        assert "UU" in result

    def test_vector_search_multiplier_constant(self):
        assert isinstance(settings.VECTOR_SEARCH_MULTIPLIER, int)
        assert settings.VECTOR_SEARCH_MULTIPLIER > 1


class TestGetSimilarPublications:
    @pytest.mark.asyncio
    async def test_ai_service_down(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        with patch.object(service, "embed", new_callable=AsyncMock) as mock_embed:
            mock_embed.side_effect = AIServiceConnectionError("AI service down")
            with pytest.raises(AIServiceConnectionError):
                await service.get_similar_publications("test prompt", "en", entity, top_k=5)

    @pytest.mark.asyncio
    async def test_empty_results(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 1024):
            result = await service.get_similar_publications("test", "en", entity, top_k=5)
            assert result == []

    @pytest.mark.asyncio
    async def test_person_scoped(self):
        service = _service()
        entity = EntityRef(id="person-123", type="person", label="Test Person")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 1024):
            await service.get_similar_publications("test", "en", entity, top_k=5)
            call_args = service.publications.find_similar_by_vector.call_args
            assert call_args.args[1] == entity or call_args.kwargs.get("entity") == entity

    @pytest.mark.asyncio
    async def test_use_hyde_generates_document_when_no_hyde_text(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(
            service, "generate_hypothetical_document", new_callable=AsyncMock, return_value="hyde doc"
        ) as mock_hyde, patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 8):
            await service.get_similar_publications("query", "en", entity, top_k=3, use_hyde=True)
        mock_hyde.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_organization_scoped(self):
        service = _service()
        entity = EntityRef(id="org-1", type="organization", label="Lab")
        service.publications.find_similar_by_vector.return_value = []
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 8):
            await service.get_similar_publications("topic", "en", entity, top_k=5)
        entity_arg = service.publications.find_similar_by_vector.call_args.args[1]
        assert entity_arg.type == "organization"

    @pytest.mark.asyncio
    async def test_score_threshold_filters_low_scores(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        service.publications.find_similar_by_vector.return_value = [
            {"doi": "10.1/a", "title": "A", "year": 2020, "category": "article", "abstract": "", "score": 0.99},
            {"doi": "10.1/b", "title": "B", "year": 2020, "category": "article", "abstract": "", "score": 0.01},
        ]
        sink: dict = {}
        token = set_debug_sink(sink)
        try:
            with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 8), patch(
                "app.services.ai.settings.VECTOR_SIMILARITY_THRESHOLD", 0.5
            ):
                result = await service.get_similar_publications("q", "en", entity, top_k=5)
            assert len(result) == 1
            assert result[0]["doi"] == "10.1/a"
            assert "vector_audit" in sink or sink.get("vector_raw_count") == 2
        finally:
            reset_debug_sink(token)

    @pytest.mark.asyncio
    async def test_publications_error_propagates(self):
        service = _service()
        entity = EntityRef(id="p1", type="person", label="Test")
        service.publications.find_similar_by_vector.side_effect = PublicationsError("neo4j")
        with patch.object(service, "embed", new_callable=AsyncMock, return_value=[0.1] * 8):
            with pytest.raises(PublicationsError):
                await service.get_similar_publications("q", "en", entity, top_k=5)
