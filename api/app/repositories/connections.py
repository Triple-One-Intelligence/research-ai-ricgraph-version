# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.config import settings
from app.exceptions import ConnectionsError
from app.repositories.driver import DriverDep
from app.repositories.cypher import load as load_cypher
from app.repositories.queries import (
    ORG_EXTERNAL_COLLABORATORS_RANKED,
    ORG_RELATED_ORGS_RANKED,
    PERSON_COLLAB_ORGANIZATIONS,
    PERSON_COLLABORATORS_RANKED,
    PERSON_IDS_IN_OWN_ORGS,
    PERSON_OWN_ORG_VALUES,
    org_members_count_query,
    org_members_query,
    org_publications_count_query,
    org_publications_query,
    org_related_orgs_count_query,
    org_related_orgs_query,
    person_collaborators_count_query,
    person_collaborators_query,
    person_organizations_count_query,
    person_organizations_query,
    person_publications_count_query,
    person_publications_query,
)
from app.schemas.connections import NameSort, PublicationsSort
from app.utils.ttl_cache import TTLCache

# Module-level cache shared across ConnectionsRepository instances (FastAPI creates a
# fresh repo per request, but the cache has to outlive a single request to be useful).
# Keyed on (query_string, frozen_params) — two identical repo calls within the TTL
# window skip Neo4j entirely, which handles the common "right panel loads → pipeline
# fires on the same entity" duplicate-fetch.
_CONNECTIONS_CACHE = TTLCache(
    name="connections",
    ttl_seconds=settings.CONNECTIONS_CACHE_TTL_SECONDS,
    max_entries=settings.CONNECTIONS_CACHE_MAX_ENTRIES,
)

# Batch affiliation lookup for topic-experts (many author ids at once).
_PERSON_ORGANIZATIONS_BATCH = load_cypher("person_organizations_batch.cypher")


def _coerce_shared_pub_count(value: Any) -> int:
    """Parse shared-publication counts from Neo4j (int/Long) for stable sorting.

    Args:
        value: Raw count value from a Neo4j result row; may be None or a Neo4j integer type.

    Returns:
        Python int count, or 0 for None or unparseable values.
    """
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _sort_collaborator_rows_by_shared_pubs_desc(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order collaborator rows by overlap count (desc), then name for deterministic ties."""
    return sorted(
        rows,
        key=lambda row: (
            -_coerce_shared_pub_count(row.get("sharedPubs")),
            (row.get("rawName") or "").lower(),
        ),
    )


def _freeze_param(value: Any) -> Any:
    """Convert param values into hashable cache-key components.

    Lists and dicts aren't hashable but appear among Neo4j params; ``exclude_categories``
    is usually a tuple already, but defensive coercion keeps the cache robust if any
    caller passes a list.

    Args:
        value: A Cypher query parameter value to make hashable.

    Returns:
        A recursively hashable representation of the value.
    """
    if isinstance(value, list):
        return ("list", tuple(_freeze_param(v) for v in value))
    if isinstance(value, dict):
        return ("dict", tuple(sorted((k, _freeze_param(v)) for k, v in value.items())))
    return value


class ConnectionsRepository:
    """Neo4j data access for entity connection and ranking queries."""

    def __init__(self, driver: DriverDep):
        self._driver = driver

    def _run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        """Execute a Cypher query (with TTL cache) and convert driver errors to domain errors.

        Opens a new session per call so concurrent pipeline queries (run via
        ``asyncio.to_thread``) each get their own connection — Neo4j sessions are not
        thread-safe. Cache lookup happens before opening the session; on a hit, Neo4j
        is never touched.

        Args:
            query: Cypher query string to execute.
            **params: Named parameters passed to the Cypher query.

        Returns:
            List of result rows as dicts.

        Raises:
            ConnectionsError: If query execution fails for any database reason.
        """
        cache_key = (query, tuple(sorted((k, _freeze_param(v)) for k, v in params.items())))

        def compute() -> list[dict[str, Any]]:
            try:
                with self._driver.session() as session:
                    return session.run(query, **params).data()
            except Exception as exc:
                raise ConnectionsError("Database query failed") from exc

        return _CONNECTIONS_CACHE.get_or_compute(cache_key, compute)

    # Keyword-only arguments (*) are enforced so callers cannot accidentally pass cursor
    # values positionally and silently bind them to the wrong parameter.

    def get_person_collaborators(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_author_id: str | None,
        exclude_categories: tuple[str, ...] = (),
        name_filter: str | None = None,
    ) -> list[dict]:
        """Fetch collaborator rows for a person with cursor and sort parameters."""
        return self._run(
            person_collaborators_query(sort),
            # Cypher parameters use camelCase to match the convention in the query strings.
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
            nameFilter=name_filter or None,
        )

    def get_person_publications(
        self,
        entity_id: str,
        *,
        sort: PublicationsSort,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
        dedup_year_fallback: int,
        year_fallback: int,
        year_from: int | None,
        year_to: int | None,
        cursor_has_year: str | None,
        cursor_year: str | None,
        cursor_key: str | None,
        cursor_doi: str | None,
        title_filter: str | None = None,
    ) -> list[dict]:
        """Fetch person publications using sort/year/cursor constraints."""
        return self._run(
            person_publications_query(sort),
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            dedupYearFallback=dedup_year_fallback,
            yearFallback=year_fallback,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            cursorHasYear=cursor_has_year,
            cursorYear=cursor_year,
            cursorKey=cursor_key,
            cursorDoi=cursor_doi,
            titleFilter=title_filter or None,
        )

    def get_org_publications(
        self,
        entity_id: str,
        *,
        sort: PublicationsSort,
        limit: int,
        exclude_categories: tuple[str, ...] = (),
        dedup_year_fallback: int,
        year_fallback: int,
        year_from: int | None,
        year_to: int | None,
        cursor_has_year: str | None,
        cursor_year: str | None,
        cursor_key: str | None,
        cursor_doi: str | None,
        title_filter: str | None = None,
    ) -> list[dict]:
        """Fetch organization publications using sort/year/cursor constraints."""
        # entityId rather than rootValue because org publications are fetched via the
        # organisation node directly, not via a person-root traversal.
        return self._run(
            org_publications_query(sort),
            entityId=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
            dedupYearFallback=dedup_year_fallback,
            yearFallback=year_fallback,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            cursorHasYear=cursor_has_year,
            cursorYear=cursor_year,
            cursorKey=cursor_key,
            cursorDoi=cursor_doi,
            titleFilter=title_filter or None,
        )

    def get_person_organizations(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
        name_filter: str | None = None,
    ) -> list[dict]:
        """Fetch a person's affiliated organizations with keyset pagination inputs."""
        return self._run(
            person_organizations_query(sort),
            rootValue=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
            nameFilter=name_filter or None,
        )

    def get_org_related_orgs(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_org_id: str | None,
        name_filter: str | None = None,
    ) -> list[dict]:
        """Fetch related organizations for an organization with keyset pagination inputs."""
        return self._run(
            org_related_orgs_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorOrganizationId=cursor_org_id,
            nameFilter=name_filter or None,
        )

    def get_org_members(
        self,
        entity_id: str,
        *,
        sort: NameSort,
        limit: int,
        cursor_name: str | None,
        cursor_author_id: str | None,
        name_filter: str | None = None,
    ) -> list[dict]:
        """Fetch organization members with name/id cursor parameters."""
        return self._run(
            org_members_query(sort),
            entityId=entity_id,
            limit=limit,
            cursorName=cursor_name,
            cursorAuthorId=cursor_author_id,
            nameFilter=name_filter or None,
        )

    def _count_scalar(self, query: str, count_cap: int, **params: Any) -> int:
        """Run a count query and return the scalar total capped at ``count_cap``.

        The service layer decides whether to expose the result as exact or "X+" based
        on whether it equals ``count_cap``. The cap-then-count Cypher lets Neo4j
        short-circuit on huge organisations.

        Args:
            query: Count Cypher query string; must accept a ``countCap`` parameter.
            count_cap: Maximum value to count up to before stopping.
            **params: Additional named parameters forwarded to the query.

        Returns:
            Integer total from the ``total`` column, or 0 when no rows are returned.
        """
        rows = self._run(query, countCap=count_cap, **params)
        return int(rows[0]["total"]) if rows else 0

    def count_person_collaborators(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        name_filter: str | None = None,
    ) -> int:
        """Return the number of collaborators for a person, capped at ``count_cap``.

        Args:
            entity_id: The person's root node value used to look up collaborators.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            exclude_categories: Node categories to exclude from the traversal.
            name_filter: Optional substring to restrict collaborators by name.

        Returns:
            Collaborator count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            person_collaborators_count_query(),
            count_cap,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            nameFilter=name_filter or None,
        )

    def count_org_members(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        """Return the number of members for an organization, capped at ``count_cap``.

        Args:
            entity_id: The organization node's entity ID.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            name_filter: Optional substring to restrict members by name.

        Returns:
            Member count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            org_members_count_query(),
            count_cap,
            entityId=entity_id,
            nameFilter=name_filter or None,
        )

    def count_person_organizations(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        """Return the number of organizations a person is affiliated with, capped at ``count_cap``.

        Args:
            entity_id: The person's root node value.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            name_filter: Optional substring to restrict organizations by name.

        Returns:
            Organization count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            person_organizations_count_query(),
            count_cap,
            rootValue=entity_id,
            nameFilter=name_filter or None,
        )

    def count_org_related_orgs(
        self,
        entity_id: str,
        *,
        count_cap: int,
        name_filter: str | None = None,
    ) -> int:
        """Return the number of related organizations for an organization, capped at ``count_cap``.

        Args:
            entity_id: The organization node's entity ID.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            name_filter: Optional substring to restrict related organizations by name.

        Returns:
            Related-organizations count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            org_related_orgs_count_query(),
            count_cap,
            entityId=entity_id,
            nameFilter=name_filter or None,
        )

    def count_person_publications(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        year_from: int | None = None,
        year_to: int | None = None,
        title_filter: str | None = None,
    ) -> int:
        """Return the number of publications for a person, capped at ``count_cap``.

        Args:
            entity_id: The person's root node value.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            exclude_categories: Node categories to exclude from the traversal.
            year_from: Optional lower bound for publication year (inclusive).
            year_to: Optional upper bound for publication year (inclusive).
            title_filter: Optional substring to restrict publications by title.

        Returns:
            Publication count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            person_publications_count_query(),
            count_cap,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            titleFilter=title_filter or None,
        )

    def count_org_publications(
        self,
        entity_id: str,
        *,
        count_cap: int,
        exclude_categories: tuple[str, ...] = (),
        year_from: int | None = None,
        year_to: int | None = None,
        title_filter: str | None = None,
    ) -> int:
        """Return the number of publications for an organization, capped at ``count_cap``.

        Args:
            entity_id: The organization node's entity ID.
            count_cap: Maximum count to return; the service layer interprets equality as "X+".
            exclude_categories: Node categories to exclude from the traversal.
            year_from: Optional lower bound for publication year (inclusive).
            year_to: Optional upper bound for publication year (inclusive).
            title_filter: Optional substring to restrict publications by title.

        Returns:
            Publication count as an integer, at most ``count_cap``.
        """
        return self._count_scalar(
            org_publications_count_query(),
            count_cap,
            entityId=entity_id,
            excludeCategories=exclude_categories,
            publicationYearFrom=year_from,
            publicationYearTo=year_to,
            titleFilter=title_filter or None,
        )

    # "Ranked" methods return items ordered by a relevance score (shared publications or
    # shared members) rather than alphabetically. They are used by the pipeline service
    # to build LLM context, not by the paginated API endpoints.

    def get_person_collaborators_ranked(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch top collaborators ranked for pipeline enrichment context."""
        rows = self._run(
            PERSON_COLLABORATORS_RANKED,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )
        # Enforce count-first ordering in Python so pipelines (e.g. NWO CV) never depend on
        # driver or planner row order when the graph query returns the correct bounded set.
        ordered = _sort_collaborator_rows_by_shared_pubs_desc(rows)
        return ordered[:limit]

    def get_person_collab_organizations(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch organizations ranked by overlap with a person's collaborators."""
        return self._run(
            PERSON_COLLAB_ORGANIZATIONS,
            rootValue=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )

    def get_org_related_orgs_ranked(self, entity_id: str, *, limit: int) -> list[dict]:
        """Fetch organizations ranked by shared-member relevance."""
        return self._run(ORG_RELATED_ORGS_RANKED, entityId=entity_id, limit=limit)

    def get_org_external_collaborators_ranked(
        self,
        entity_id: str,
        *,
        exclude_categories: tuple[str, ...] = (),
        limit: int,
    ) -> list[dict]:
        """Fetch non-member collaborators ranked by shared publications.

        External collaborators are people who have co-authored with organisation members
        but are not themselves members of the organisation.
        """
        rows = self._run(
            ORG_EXTERNAL_COLLABORATORS_RANKED,
            entityId=entity_id,
            excludeCategories=exclude_categories,
            limit=limit,
        )
        ordered = _sort_collaborator_rows_by_shared_pubs_desc(rows)
        return ordered[:limit]

    def get_person_own_org_values(self, person_id: str) -> list[str]:
        """Return distinct organisation node `value` strings linked from the person-root.

        When empty, callers treat every other researcher as external to the anchor's
        organisations (product rule for missing affiliation data).
        """
        rows = self._run(PERSON_OWN_ORG_VALUES, personId=person_id)
        if not rows:
            return []
        vals = rows[0].get("own_org_values") or []
        return [v for v in vals if isinstance(v, str) and v]

    def get_person_ids_in_own_orgs(
        self, candidate_ids: list[str], own_org_values: list[str]
    ) -> set[str]:
        """Return the subset of candidate person-root ids that link to any listed organisation.

        Used to drop same-organisation colleagues before ranking external topical matches.
        """
        if not candidate_ids or not own_org_values:
            return set()
        rows = self._run(
            PERSON_IDS_IN_OWN_ORGS,
            candidateIds=candidate_ids,
            ownOrgValues=own_org_values,
        )
        return {
            str(r["internal_id"])
            for r in rows
            if r.get("internal_id") is not None
        }

    def get_organizations_for_author_ids(self, author_ids: list[str]) -> list[dict]:
        """Return affiliation rows (author_id, organization_id, name) for many persons at once.

        Raises:
            ConnectionsError: If the query fails.
        """
        if not author_ids:
            return []
        return self._run(_PERSON_ORGANIZATIONS_BATCH, authorIds=author_ids)
