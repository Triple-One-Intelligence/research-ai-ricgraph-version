# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.config import settings
from app.exceptions import PublicationsError
from app.repositories.cypher import load as load_cypher
from app.repositories.driver import VECTOR_INDEX_NAME, DriverDep
from app.schemas.ai import EntityRef
from app.utils.formatters import clean_name, clean_title
from app.utils.pagination import parse_year

_PERSON_SIMILAR_PUBLICATIONS = load_cypher("person_similar_publications.cypher")
_ORG_SIMILAR_PUBLICATIONS = load_cypher("org_similar_publications.cypher")
_GLOBAL_SIMILAR_PUBLICATIONS = load_cypher("global_similar_publications.cypher")
_ORG_TOPIC_EXPERT_EDGES = load_cypher("org_topic_expert_edges.cypher")
_PERSON_DISPLAY_NAMES_BATCH = load_cypher("person_display_names_batch.cypher")
_ABSTRACTS_BY_DOI = load_cypher("abstracts_by_doi.cypher")
_PUBLICATION_DETAILS = load_cypher("publication_details_by_doi.cypher")
_PUBLICATION_AUTHORS = load_cypher("publication_authors_by_doi.cypher")
_PUBLICATION_AUTHOR_ROOTS_FOR_DOIS = load_cypher("publication_author_roots_for_dois.cypher")


class PublicationsRepository:
    """Neo4j data access for publication and vector search queries."""

    def __init__(self, driver: DriverDep):
        self._driver = driver

    def _run(self, query: str, **params) -> list[dict]:
        """Execute a publications query and normalize database failures.

        Args:
            query: Cypher query string to execute.
            **params: Named parameters passed to the Cypher query.

        Returns:
            List of result rows as dicts.

        Raises:
            PublicationsError: If Neo4j query execution fails.
        """
        try:
            with self._driver.session() as session:
                return session.run(query, **params).data()
        except Exception as exc:
            raise PublicationsError("Database query failed") from exc

    def find_similar_by_vector(
        self,
        embedding: list[float],
        entity: EntityRef,
        top_k: int,
        fetch_limit: int | None = None,
        *,
        search_k_multiplier: int | None = None,
    ) -> list[dict]:
        """Return publications similar to the embedding vector, scoped to an entity.

        Each row includes the raw similarity ``score`` so callers can apply a threshold
        and post-filters (year range, etc.) in Python without re-running the vector query.

        Args:
            embedding: Dense embedding vector to query against the vector index.
            entity: Entity (person or organization) whose publications to search within.
            top_k: Number of final results to return after entity filtering.
            fetch_limit: Override how many rows are returned; defaults to ``top_k``.
            search_k_multiplier: Scales how many vector-index candidates Neo4j retrieves
                before entity filtering; defaults to ``settings.VECTOR_SEARCH_MULTIPLIER``.

        Returns:
            List of dicts with keys ``doi``, ``title``, ``year``, ``category``,
            ``abstract``, and ``score``.

        Raises:
            PublicationsError: If the vector search query fails.
        """
        query = _PERSON_SIMILAR_PUBLICATIONS if entity.type == "person" else _ORG_SIMILAR_PUBLICATIONS
        effective_limit = fetch_limit if fetch_limit is not None else top_k
        mult = search_k_multiplier if search_k_multiplier is not None else settings.VECTOR_SEARCH_MULTIPLIER
        rows = self._run(
            query,
            indexName=VECTOR_INDEX_NAME,
            searchK=top_k * mult,
            prompt_embedding=embedding,
            entityId=entity.id,
            limit=effective_limit,
        )
        return [
            {
                "doi": row["doi"],
                "title": row["title"],
                "year": row["year"],
                "category": row["category"],
                "abstract": row["abstract"],
                "score": row["score"],
            }
            for row in rows
        ]

    def find_similar_by_vector_global(
        self,
        embedding: list[float],
        *,
        top_k: int,
        fetch_limit: int | None = None,
        exclude_dois: tuple[str, ...] | list[str] = (),
    ) -> list[dict]:
        """Vector search across all indexed publications, optionally excluding DOIs.

        `top_k` scales `searchK` via `settings.VECTOR_SEARCH_MULTIPLIER` like the scoped queries;
        `fetch_limit` caps how many rows are returned after ordering by similarity score.
        """
        effective_limit = fetch_limit if fetch_limit is not None else top_k
        exclude = list(exclude_dois) if exclude_dois else []
        rows = self._run(
            _GLOBAL_SIMILAR_PUBLICATIONS,
            indexName=VECTOR_INDEX_NAME,
            searchK=top_k * settings.VECTOR_SEARCH_MULTIPLIER,
            prompt_embedding=embedding,
            excludeDois=exclude,
            limit=effective_limit,
        )
        return [
            {
                "doi": row["doi"],
                "title": row["title"],
                "year": row["year"],
                "category": row["category"],
                "abstract": row["abstract"],
                "score": row["score"],
            }
            for row in rows
        ]

    def find_author_roots_for_dois(self, dois: list[str]) -> list[dict]:
        """Return rows `{doi, author_id, rawName}` for all person-roots on the given DOIs.

        Empty input short-circuits so callers avoid a useless round-trip.
        """
        if not dois:
            return []
        rows = self._run(_PUBLICATION_AUTHOR_ROOTS_FOR_DOIS, dois=dois)
        return [
            {
                "doi": row["doi"],
                "author_id": row["author_id"],
                "rawName": row.get("rawName"),
            }
            for row in rows
            if row.get("doi") and row.get("author_id")
        ]

    def find_org_topic_expert_edges(
        self,
        organization_id: str,
        rows: list[dict],
        *,
        exclude_categories: tuple[str, ...] = (),
    ) -> list[dict]:
        """Resolve organisation members who authored the given scored publications.

        Each entry in `rows` must include ``doi`` and ``score`` as returned from vector search.

        Raises:
            PublicationsError: If the query fails.
        """
        if not rows:
            return []
        raw = self._run(
            _ORG_TOPIC_EXPERT_EDGES,
            entityId=organization_id,
            rows=rows,
            excludeCategories=list(exclude_categories),
        )
        return [
            {
                "author_id": row["author_id"],
                "doi": row["doi"],
                "score": float(row["score"]),
                "title": row.get("title"),
            }
            for row in raw
        ]

    def find_display_names_batch(self, author_ids: list[str]) -> dict[str, str]:
        """Resolve display names for person-root ids using FULL_NAME preference rules.

        Raises:
            PublicationsError: If the query fails.
        """
        if not author_ids:
            return {}
        rows = self._run(_PERSON_DISPLAY_NAMES_BATCH, authorIds=author_ids)
        return {row["author_id"]: row["rawName"] for row in rows if row.get("rawName")}

    def find_details_by_doi(self, doi: str) -> dict | None:
        """Return full publication details (title, year, category, abstract, authors) for a DOI.

        Raises:
            PublicationsError: If either query fails.
        """
        rows = self._run(_PUBLICATION_DETAILS, doi=doi)
        if not rows:
            return None
        row = rows[0]
        author_rows = self._run(_PUBLICATION_AUTHORS, doi=doi)
        return {
            "doi": row["doi"],
            "title": clean_title(row.get("title")),
            "year": parse_year(row.get("year")),
            "category": row.get("category"),
            "abstract": row.get("abstract"),
            "authors": [
                name
                for r in author_rows
                if (name := clean_name(r.get("author")))
            ],
        }

    def find_abstracts_by_doi(self, dois: list[str]) -> dict[str, str]:
        """Fetch known abstracts keyed by DOI for the requested list.

        Raises:
            PublicationsError: If the abstracts query fails.
        """
        if not dois:
            return {}
        rows = self._run(_ABSTRACTS_BY_DOI, dois=dois)
        return {row["doi"]: row["abstract"] for row in rows}
