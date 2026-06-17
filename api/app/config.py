# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="forbid", env_ignore_empty=True)

    # Required — no defaults, so startup fails immediately if these are missing.
    REMOTE_NEO4J_URL: str
    REMOTE_NEO4J_USER: str
    REMOTE_NEO4J_PASS: str
    AI_SERVICE_URL: str

    CHAT_MODEL: str = "command-r:35b"
    CHAT_MAX_TOKENS: int = 2048
    # Must be >= CHAT_MAX_TOKENS + the size of the largest prompt we send.
    CHAT_CONTEXT_WINDOW: int = 32768

    EMBED_MODEL: str = "snowflake-arctic-embed2"
    # Must match the dimensionality of EMBED_MODEL; changing this after indexing requires rebuilding the vector index.
    EMBED_DIMENSIONS: int = 1024
    # Ollama embed: at least one GPU layer when a GPU is available (0 = CPU-only, e.g. to reserve GPU for chat).
    EMBED_NUM_GPU: int = 1

    # In-memory embed cache: identical prompt + model hits RAM instead of Ollama. Set TTL to 0 to disable.
    EMBED_CACHE_TTL_SECONDS: int = 300
    EMBED_CACHE_MAX_ENTRIES: int = 512

    # In-memory HyDE-output cache: keyed by (entity, prompt, language, HYDE_MODEL, context_titles).
    # Skips the HyDE LLM call entirely on repeat (~0.5–1.5s savings per hit). The per-pipeline
    # default prompts are fixed strings, so the same default exec-summary request for the same
    # entity hits 100% after the first call. Custom user prompts still miss first time.
    # Larger max than embed cache because each entry is ~400 bytes vs ~8KB for an embedding.
    HYDE_CACHE_TTL_SECONDS: int = 900
    HYDE_CACHE_MAX_ENTRIES: int = 2048

    # T1 topic-extraction JSON cache: keyed by batch content hash + language.
    TOPIC_EXTRACTION_CACHE_TTL_SECONDS: int = 900
    TOPIC_EXTRACTION_CACHE_MAX_ENTRIES: int = 2048

    # Top-research-topics: env-tunable caps.
    TOPIC_MINING_ORG_POOL_LIMIT: int = 300
    TOPIC_MINING_ORG_YEAR_BUCKETS: int = 5
    TOPIC_MINING_ORG_FETCH_LIMIT: int = 300
    TOPIC_MINING_RESULT_CACHE_TTL_SECONDS: int = 3600
    TOPIC_MINING_RESULT_CACHE_MAX_ENTRIES: int = 256
    TOPIC_EXTRACTION_PARALLEL_BATCHES: int = 6
    TOPIC_EMBED_PARALLEL: int = 8

    # In-memory cache for ConnectionsRepository results. Targets the "right panel loads
    # → user clicks pipeline" pattern where both consumers fetch the same entity within
    # seconds. A 60s window stays well under the harvester's update cadence. Set TTL to 0
    # to disable (useful during harvester integration tests).
    CONNECTIONS_CACHE_TTL_SECONDS: int = 60
    CONNECTIONS_CACHE_MAX_ENTRIES: int = 256

    # When true, log rag_timing lines (ms) for embed vs Neo4j vs pipeline phases — set RAG_TIMING=1 to profile.
    RAG_TIMING: bool = False

    # HyDE uses a smaller/faster model to generate a hypothetical abstract for vector search.
    # Empty string means "use CHAT_MODEL" — resolved at read-time by hyde_model().
    HYDE_MODEL: str = ""

    # Cosine-similarity floor applied to vector-search hits. Below this, the retrieved
    # publication is treated as off-topic and dropped before the LLM sees it.
    VECTOR_SIMILARITY_THRESHOLD: float = 0.3
    # Over-fetch factor for vector index queries: entity/year filtering can discard most
    # raw candidates, so we retrieve top_k × VECTOR_SEARCH_MULTIPLIER rows from Neo4j
    # before applying those filters, ensuring top_k results survive.
    VECTOR_SEARCH_MULTIPLIER: int = 25

    # When true, /pipeline/* emits an SSE `debug` event with retrieval internals
    # (system prompt, retrieved publications, HyDE text, models, llm_opts) before the token stream.
    # The frontend only shows its debug panel when this is enabled AND VITE_DEBUG is set.
    PIPELINE_DEBUG: bool = False

    # Timeout in seconds for individual AI service POST requests (embed + chat).
    AI_SERVICE_TIMEOUT: float = 60.0
    # Timeout in seconds for /ready health-check probes (Neo4j + AI service).
    HEALTH_CHECK_TIMEOUT: float = 3.0
    # Timeout in seconds for the full LLM stream (covers the entire stream duration, not just TFFT).
    STREAM_TIMEOUT: float = 300.0
    # Timeout in seconds for OpenAlex HTTP requests in enrichment scripts.
    OPENALEX_TIMEOUT: float = 15.0

    # Neo4j startup retry parameters for connect_to_database().
    DB_CONNECT_MAX_RETRIES: int = 10
    DB_CONNECT_RETRY_DELAY: float = 3.0

    # Budget in milliseconds for right-column (connections + autocomplete) endpoints.
    # Breaches are logged as warnings so ops sees slow Neo4j paths without a dedicated metrics system.
    RIGHT_COLUMN_BUDGET_MS: int = 5_000

    # Max tokens for HyDE hypothetical-abstract generation. 220 fits the 80-120 word target
    # in HYDE_PROMPT with a small safety margin; longer generations add latency without
    # improving retrieval quality since the output is only fed to the embedding model.
    HYDE_NUM_PREDICT: int = 220

    # Upper bound for section-count queries. When the cypher returns exactly this value,
    # the frontend displays "{cap-1}+" instead of an exact number.
    CONNECTIONS_COUNT_CAP: int = 501

    LOGLEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:5173,https://localhost:3000"
    OPENALEX_MAILTO: str = ""

    # Pure API — only required by scripts/enrich_departments.py, not by the API server.
    PURE_URL: str = ""
    PURE_API_KEY: str = ""

    # Max Neo4j fulltext rows fetched before keyword filter and ranking (raw env).
    # Effective value is clamped in AutocompleteService: at least max(50, API limit), at most 2000.
    AUTOCOMPLETE_FULLTEXT_CANDIDATE_LIMIT: int = 300
    # Strong boost when normalized candidate equals the full normalized query.
    AUTOCOMPLETE_FULL_QUERY_EXACT_WEIGHT: float = 120.0
    # High boost when candidate starts with the full normalized query.
    AUTOCOMPLETE_FULL_QUERY_PREFIX_WEIGHT: float = 70.0
    # Moderate boost when full normalized query appears anywhere in candidate.
    AUTOCOMPLETE_FULL_QUERY_CONTAINS_WEIGHT: float = 25.0
    # Boost when candidate starts with the first query token.
    AUTOCOMPLETE_FIRST_TOKEN_PREFIX_WEIGHT: float = 20.0
    # Per-token boost for token starts at start/word-boundary position.
    AUTOCOMPLETE_KEYWORD_BOUNDARY_WEIGHT: float = 14.0
    # Per-token fallback boost for generic substring token matches.
    AUTOCOMPLETE_KEYWORD_CONTAINS_WEIGHT: float = 5.0
    # Slight preference for "Surname, Given" style display names.
    AUTOCOMPLETE_FORMAT_COMMA_WEIGHT: float = 1.5
    # Slight preference for multi-word names over single token values.
    AUTOCOMPLETE_FORMAT_SPACE_WEIGHT: float = 1.0
    # Small bonus for concise names (<=20 chars) to avoid noisy long labels.
    AUTOCOMPLETE_BREVITY_SHORT_WEIGHT: float = 2.0
    # Smaller bonus for medium names (<=40 chars).
    AUTOCOMPLETE_BREVITY_MEDIUM_WEIGHT: float = 1.0
    # Scales Lucene/Neo4j ftScore before adding it to other ranking signals.
    AUTOCOMPLETE_FT_SCORE_MULTIPLIER: float = 8.0

    @field_validator("LOGLEVEL")
    @classmethod
    def _validate_loglevel(cls, v: str) -> str:
        """Normalize and validate configured log level.

        Args:
            v: Raw log level string from the environment.

        Returns:
            Upper-cased log level string.

        Raises:
            ValueError: If the provided log level is not one of the supported values.
        """
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in valid:
            raise ValueError(f"LOGLEVEL must be one of {valid}, got {v!r}")
        return upper

    @field_validator("RAG_TIMING", mode="before")
    @classmethod
    def _validate_rag_timing(cls, v: object) -> bool:
        """Coerce environment string values for RAG_TIMING to bool.

        Accepts ``1``, ``true``, or ``yes`` (case-insensitive) as truthy; everything
        else (including empty string and ``None``) coerces to ``False``.

        Args:
            v: Raw value from the environment before Pydantic type coercion.

        Returns:
            Boolean representation of the profiling toggle.
        """
        if v is None or v == "":
            return False
        if isinstance(v, bool):
            return v
        return str(v).lower() in ("1", "true", "yes")


settings = Settings()


def hyde_model() -> str:
    """Return the model used for HyDE, falling back to CHAT_MODEL when unset.

    Returns:
        Model name string to use for hypothetical document generation.
    """
    return settings.HYDE_MODEL or settings.CHAT_MODEL


# Per-pipeline LLM option presets merged into the Ollama `options` field on chat requests.
# Kept as module-level constants (not env-driven) because they are internal tuning knobs
# rather than deployment-varying configuration.
LLM_OPTS_SYNTHESIS: dict = {"temperature": 0.3, "top_k": 40, "top_p": 0.9, "repeat_penalty": 1.1}
LLM_OPTS_FACTUAL_LIST: dict = {"temperature": 0.0, "top_k": 10, "top_p": 0.8, "repeat_penalty": 1.15}
# temperature 0.1 (not 0.0) prevents the model from pattern-completing fake entries when real
# publications have sparse abstracts — at true 0.0, once it sees "Title, Year=2011" it will
# often continue "Title, Year=2010" even if no such paper was given in context.
LLM_OPTS_FACTUAL_PROSE: dict = {"temperature": 0.1, "top_k": 20, "top_p": 0.85, "repeat_penalty": 1.15}
LLM_OPTS_HYDE: dict = {"temperature": 0.3, "top_k": 40, "top_p": 0.9}
