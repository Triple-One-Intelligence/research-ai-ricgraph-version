# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import os
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.responses import StreamingResponse

from app.config import settings
from app.exceptions import AIServiceConnectionError, AIServiceResponseError
from app.services.ai import AIService, clear_embed_cache


def _service(http_client=None):
    return AIService(publications=MagicMock(), http_client=http_client or MagicMock())


class TestConfigDefaults:
    def test_ai_service_url_from_env(self):
        assert settings.AI_SERVICE_URL == os.environ["AI_SERVICE_URL"]

    def test_chat_model_default(self):
        assert settings.CHAT_MODEL == os.getenv("CHAT_MODEL", "command-r:35b")

    def test_embed_model_default(self):
        assert settings.EMBED_MODEL == os.getenv("EMBED_MODEL", "snowflake-arctic-embed2")

    def test_embed_dimensions_default(self):
        assert settings.EMBED_DIMENSIONS == int(os.getenv("EMBED_DIMENSIONS", "1024"))

    def test_chat_max_tokens_default(self):
        assert settings.CHAT_MAX_TOKENS == int(os.getenv("CHAT_MAX_TOKENS", "2048"))

    def test_embed_num_gpu_default(self):
        assert settings.EMBED_NUM_GPU == int(os.getenv("EMBED_NUM_GPU", "1"))

    def test_rag_timing_flag_is_boolean(self):
        # RAG_TIMING toggles structured rag_timing log lines for profiling.
        assert isinstance(settings.RAG_TIMING, bool)


class TestPost:
    @pytest.mark.asyncio
    async def test_successful_request(self):
        mock_response = AsyncMock()
        mock_response.json = lambda: {"result": "ok"}
        mock_response.raise_for_status = lambda: None

        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        service = _service(http_client=mock_client)
        result = await service._post("http://fake/api", {"key": "val"})

        assert result == {"result": "ok"}
        mock_client.post.assert_called_once_with("http://fake/api", json={"key": "val"}, timeout=60.0)

    @pytest.mark.asyncio
    async def test_request_error_raises(self):
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.RequestError("connection failed", request=None)

        service = _service(http_client=mock_client)
        with pytest.raises(AIServiceConnectionError, match="connection failed"):
            await service._post("http://fake/api", {})

    @pytest.mark.asyncio
    async def test_http_status_error_raises(self):
        mock_response = AsyncMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("server error", request=None, response=mock_response)
        )

        mock_client = AsyncMock()
        mock_client.post.return_value = mock_response

        service = _service(http_client=mock_client)
        with pytest.raises(AIServiceResponseError):
            await service._post("http://fake/api", {})


class TestEmbed:
    @pytest.mark.asyncio
    async def test_returns_embedding_vector(self):
        fake_vector = [0.1, 0.2, 0.3]
        service = _service()

        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": [fake_vector]},
        ):
            result = await service.embed("hello world")

        assert result == fake_vector

    @pytest.mark.asyncio
    async def test_builds_correct_request(self):
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.1]]})

        with patch.object(service, "_post", mock_post):
            await service.embed("test input")

        mock_post.assert_called_once_with(
            f"{settings.AI_SERVICE_URL}/api/embed",
            {
                "input": "test input",
                "model": settings.EMBED_MODEL,
                "options": {"num_gpu": settings.EMBED_NUM_GPU},
            },
        )

    @pytest.mark.asyncio
    async def test_empty_embeddings_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": []},
        ):
            with pytest.raises(AIServiceResponseError, match="empty embeddings"):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_none_embeddings_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": None},
        ):
            with pytest.raises(AIServiceResponseError):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_empty_inner_list_raises(self):
        service = _service()
        with patch.object(
            service,
            "_post",
            new_callable=AsyncMock,
            return_value={"embeddings": [[]]},
        ):
            with pytest.raises(AIServiceResponseError):
                await service.embed("hello")

    @pytest.mark.asyncio
    async def test_embed_records_cache_hit_in_debug_sink(self):
        await clear_embed_cache()
        service = _service()
        sink: dict = {}
        from app.services.pipeline_instrumentation import reset_debug_sink, set_debug_sink

        token = set_debug_sink(sink)
        try:
            mock_post = AsyncMock(return_value={"embeddings": [[0.1, 0.2]]})
            with patch.object(service, "_post", mock_post):
                await service.embed("cached once")
                await service.embed("cached once")
        finally:
            reset_debug_sink(token)
        assert sink.get("embed_cache_hit") is True
        assert mock_post.call_count == 1

    @pytest.mark.asyncio
    async def test_embed_cache_reuses_first_response(self):
        # Identical prompt hits cache; Ollama is called once.
        await clear_embed_cache()
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.1, 0.2]]})
        with patch.object(service, "_post", mock_post):
            first = await service.embed("same prompt")
            second = await service.embed("same prompt")
        assert first == second == [0.1, 0.2]
        assert mock_post.call_count == 1

    @pytest.mark.asyncio
    async def test_embed_cache_disabled_when_ttl_zero(self):
        # TTL 0 skips cache so every call hits the AI service.
        await clear_embed_cache()
        service = _service()
        mock_post = AsyncMock(return_value={"embeddings": [[0.9]]})
        with patch.object(settings, "EMBED_CACHE_TTL_SECONDS", 0):
            with patch.object(service, "_post", mock_post):
                await service.embed("dup")
                await service.embed("dup")
        assert mock_post.call_count == 2

    @pytest.mark.asyncio
    async def test_embed_cache_lru_eviction(self):
        # Fill cache beyond EMBED_CACHE_MAX_ENTRIES and assert oldest entry is evicted.
        await clear_embed_cache()
        max_entries = 3
        service = _service()
        call_count = 0

        async def fake_post(url, payload):
            nonlocal call_count
            call_count += 1
            return {"embeddings": [[float(call_count)]]}

        with patch.object(settings, "EMBED_CACHE_MAX_ENTRIES", max_entries):
            with patch.object(service, "_post", side_effect=fake_post):
                # Fill cache to capacity with distinct prompts.
                await service.embed("prompt_0")
                await service.embed("prompt_1")
                await service.embed("prompt_2")
                assert call_count == 3

                # Insert one more — should evict the oldest ("prompt_0").
                await service.embed("prompt_3")
                assert call_count == 4

                # "prompt_1" should still be cached.
                await service.embed("prompt_1")
                assert call_count == 4

                # "prompt_0" was evicted — fetching it requires a new call.
                await service.embed("prompt_0")
                assert call_count == 5


class TestStreamingChat:
    def test_streaming_chat_delegates_to_stream_llm_response(self):
        mock_http_client = MagicMock()
        service = _service(http_client=mock_http_client)
        payload = {
            "model": "test-model",
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
            "options": {},
        }
        initial_event = {"debug": True}
        sources_event = [{"doi": "10.1/a"}]

        with patch("app.services.ai.stream_llm_response") as mock_stream:
            mock_stream.return_value = MagicMock(spec=StreamingResponse)
            result = service.streaming_chat(
                payload,
                initial_event=initial_event,
                sources_event=sources_event,
            )

        mock_stream.assert_called_once_with(
            mock_http_client,
            payload,
            initial_event=initial_event,
            sources_event=sources_event,
            entity_mentions_event=None,
            request_start=None,
        )
        assert result is mock_stream.return_value
