# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import asyncio
from typing import cast

from app.config import settings
from app.dependencies import ConnectionsRepoDep
from app.exceptions import InvalidEntityTypeError, InvalidSortError
from app.schemas.connections import (
    DEFAULT_ORGANIZATIONS_SORT,
    DEFAULT_PEOPLE_SORT,
    DEFAULT_PUBLICATIONS_SORT,
    PUBLICATION_YEAR_DEDUP_FALLBACK,
    PUBLICATION_YEAR_MISSING_FALLBACK_ASC,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
    VALID_NAME_SORTS,
    VALID_PUBLICATIONS_SORTS,
    ConnectionsPayload,
    HighlightsResponse,
    NameSort,
    PublicationsResult,
    PublicationsSort,
)
from app.schemas.entities import Member, Organization, Person
from app.services.interfaces import AbstractConnectionsService
from app.utils.formatters import clean_name, format_members, format_organizations, format_people, format_publications
from app.utils.pagination import (
    decode_cursor_pair,
    decode_publication_cursor,
    extract_publication_cursor,
)

# Validation helpers are called by every public method so invalid inputs are rejected
# before any database query is issued. They raise ValueError subclasses so routers can
# forward the message directly as a 400 response detail.


def validate_entity_type(entity_type: str) -> None:
    """Validate supported entity types used by connections endpoints.

    Raises:
        InvalidEntityTypeError: If `entity_type` is not `person` or `organization`.
    """
    if entity_type not in {"person", "organization"}:
        raise InvalidEntityTypeError("entity_type must be 'person' or 'organization'")


def validate_name_sort(sort: str) -> NameSort:
    """Validate and narrow a name sort value from request input.

    ``cast()`` is used after the set membership check because mypy/pyright cannot infer
    the type narrowing from a set lookup alone.

    Raises:
        InvalidSortError: If `sort` is not a supported name sort literal.
    """
    if sort not in VALID_NAME_SORTS:
        raise InvalidSortError("sort must be 'name_asc' or 'name_desc'")
    return cast(NameSort, sort)


def validate_publications_sort(sort: str) -> PublicationsSort:
    """Validate and narrow a publications sort value from request input.

    Raises:
        InvalidSortError: If `sort` is not one of the supported publication sorts.
    """
    if sort not in VALID_PUBLICATIONS_SORTS:
        allowed = ", ".join(sorted(VALID_PUBLICATIONS_SORTS))
        raise InvalidSortError(f"sort must be one of: {allowed}")
    return cast(PublicationsSort, sort)


class ConnectionsService(AbstractConnectionsService):
    def __init__(self, repo: ConnectionsRepoDep):
        self.repo = repo

    async def get_connections(
        self,
        entity_id: str,
        entity_type: str,
        max_publications: int = 50,
        max_collaborators: int = 50,
        max_organizations: int = 50,
        max_members: int = 50,
        collaborators_sort: NameSort = DEFAULT_PEOPLE_SORT,
        publications_sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
        organizations_sort: NameSort = DEFAULT_ORGANIZATIONS_SORT,
        members_sort: NameSort = DEFAULT_PEOPLE_SORT,
        publication_year_from: int | None = None,
        publication_year_to: int | None = None,
    ) -> ConnectionsPayload:
        """Fetch all connection collections for an entity in one round trip.

        Bulk endpoint for the initial page load — replaces four separate requests.
        Each collection is requested with ``max + 1`` items so the router can detect a
        next page without a separate COUNT query.

        Entity type determines which collections are populated::

            person       → collaborators, publications, organizations (affiliations), members=[]
            organization → collaborators=[], publications, organizations (related), members

        The three active collections run concurrently via ``asyncio.to_thread``; each
        sub-method opens its own Neo4j session (the driver is thread-safe, sessions are not
        shared), turning ~3×500 ms sequential into ~500 ms wall time on a cold cache.

        Args:
            publication_year_from: Inclusive lower bound used for publication filtering.
            publication_year_to: Inclusive upper bound used for publication filtering.

        Raises:
            InvalidEntityTypeError: If `entity_type` is unsupported.
            InvalidSortError: If any provided sort value is invalid.
            InvalidCursorError: If an embedded cursor passed to child methods is invalid.
            ConnectionsError: If an underlying repository query fails.
        """
        # Validate once up-front so invalid input fails fast before any worker thread starts.
        validate_entity_type(entity_type)

        pub_task = asyncio.to_thread(
            self.get_publications,
            entity_id,
            entity_type,
            fetch_limit=max_publications,
            sort=publications_sort,
            publication_year_from=publication_year_from,
            publication_year_to=publication_year_to,
        )
        org_task = asyncio.to_thread(
            self.get_organizations,
            entity_id, entity_type, max_organizations, sort=organizations_sort,
        )
        # Third collection depends on entity type: collaborators for persons, members for orgs.
        # For the inactive branch we pass an already-resolved [] so the gather shape stays uniform.
        if entity_type == "person":
            people_task = asyncio.to_thread(
                self.get_collaborators,
                entity_id, entity_type, max_collaborators, sort=collaborators_sort,
            )
        else:
            people_task = asyncio.to_thread(
                self.get_members,
                entity_id, entity_type, max_members, sort=members_sort,
            )

        pub_result, organizations, people = await asyncio.gather(pub_task, org_task, people_task)

        if entity_type == "person":
            return {
                "collaborators": people,
                "publications": pub_result["publications"],
                "organizations": organizations,
                "members": [],
                "publications_cursor": pub_result["cursor"],
            }
        return {
            "collaborators": [],
            "publications": pub_result["publications"],
            "organizations": organizations,
            "members": people,
            "publications_cursor": pub_result["cursor"],
        }

    async def get_counts(
        self,
        entity_id: str,
        entity_type: str,
        publication_year_from: int | None = None,
        publication_year_to: int | None = None,
        people_name_filter: str | None = None,
        publications_title_filter: str | None = None,
        organizations_name_filter: str | None = None,
    ) -> dict[str, dict[str, int | bool]]:
        """Return capped section counts for the right-panel badges.

        Each section's response is `{count, capped}` — `capped` is True when the cap
        was hit (i.e. the real count is ≥ COUNT_CAP-1). Sections that don't apply to
        the entity type are returned with count=0, capped=False.
        """
        validate_entity_type(entity_type)

        # All four section counts run concurrently; each opens its own Neo4j session.
        # Gathering means wall time = max of the four, not their sum.
        if entity_type == "person":
            people_task = asyncio.to_thread(
                self.repo.count_person_collaborators,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                name_filter=people_name_filter,
            )
            members_count = 0
            members_capped = False
            orgs_task = asyncio.to_thread(
                self.repo.count_person_organizations,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                name_filter=organizations_name_filter,
            )
            pubs_task = asyncio.to_thread(
                self.repo.count_person_publications,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                year_from=publication_year_from,
                year_to=publication_year_to,
                title_filter=publications_title_filter,
            )
            people_count, orgs_count, pubs_count = await asyncio.gather(
                people_task, orgs_task, pubs_task,
            )
            collaborators_count, collaborators_capped = people_count, people_count >= settings.CONNECTIONS_COUNT_CAP
        else:
            members_task = asyncio.to_thread(
                self.repo.count_org_members,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                name_filter=people_name_filter,
            )
            orgs_task = asyncio.to_thread(
                self.repo.count_org_related_orgs,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                name_filter=organizations_name_filter,
            )
            pubs_task = asyncio.to_thread(
                self.repo.count_org_publications,
                entity_id,
                count_cap=settings.CONNECTIONS_COUNT_CAP,
                year_from=publication_year_from,
                year_to=publication_year_to,
                title_filter=publications_title_filter,
            )
            members_count, orgs_count, pubs_count = await asyncio.gather(
                members_task, orgs_task, pubs_task,
            )
            collaborators_count = 0
            collaborators_capped = False
            members_capped = members_count >= settings.CONNECTIONS_COUNT_CAP

        return {
            "collaborators": {
                "count": min(collaborators_count, settings.CONNECTIONS_COUNT_CAP - 1),
                "capped": collaborators_capped,
            },
            "publications": {
                "count": min(pubs_count, settings.CONNECTIONS_COUNT_CAP - 1),
                "capped": pubs_count >= settings.CONNECTIONS_COUNT_CAP,
            },
            "organizations": {
                "count": min(orgs_count, settings.CONNECTIONS_COUNT_CAP - 1),
                "capped": orgs_count >= settings.CONNECTIONS_COUNT_CAP,
            },
            "members": {
                "count": min(members_count, settings.CONNECTIONS_COUNT_CAP - 1),
                "capped": members_capped,
            },
        }

    def get_collaborators(
        self,
        entity_id: str,
        entity_type: str,
        max_collaborators: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_PEOPLE_SORT,
        name_filter: str | None = None,
    ) -> list[Person]:
        """Return collaborators for a person entity with keyset pagination.

        Collaborators only exist for person entities; returns ``[]`` for organisations so
        callers do not need a separate entity-type check.

        Raises:
            InvalidEntityTypeError: If `entity_type` is unsupported.
            InvalidSortError: If `sort` is not supported.
            InvalidCursorError: If `cursor` cannot be decoded.
            ConnectionsError: If the repository query fails.
        """
        validate_entity_type(entity_type)
        if entity_type == "organization":
            return []
        normalized_sort = validate_name_sort(sort)
        # decode_cursor_pair returns (None, None) on a first-page request (no cursor).
        # The repository passes these directly to Cypher, where IS NULL matches the first page.
        cursor_name, cursor_author_id = decode_cursor_pair(cursor, "name", "author_id")
        rows = self.repo.get_person_collaborators(
            entity_id,
            sort=normalized_sort,
            limit=max_collaborators,
            cursor_name=cursor_name,
            cursor_author_id=cursor_author_id,
            name_filter=name_filter,
        )
        return format_people(rows)

    def get_publications(
        self,
        entity_id: str,
        entity_type: str,
        fetch_limit: int,
        cursor: str | None = None,
        sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
        publication_year_from: int | None = None,
        publication_year_to: int | None = None,
        title_filter: str | None = None,
    ) -> PublicationsResult:
        """Return publications for an entity with cursor and year-range support.

        ``year_fallback`` is chosen to match the sort direction so publications without a
        parseable year always sink to the bottom, regardless of ascending vs descending order.

        Args:
            publication_year_from: Inclusive year lower bound; ignored when `None`.
            publication_year_to: Inclusive year upper bound; ignored when `None`.

        Raises:
            InvalidEntityTypeError: If `entity_type` is unsupported.
            InvalidSortError: If `sort` is not supported.
            InvalidCursorError: If `cursor` cannot be decoded for the selected sort mode.
            ConnectionsError: If the repository query fails.
        """
        validate_entity_type(entity_type)
        normalized_sort = validate_publications_sort(sort)
        cursor_has_year, cursor_year, cursor_key, cursor_doi = decode_publication_cursor(cursor, normalized_sort)
        year_fallback = (
            PUBLICATION_YEAR_MISSING_FALLBACK_DESC
            if normalized_sort == "year_desc"
            else PUBLICATION_YEAR_MISSING_FALLBACK_ASC
        )
        common = dict(
            sort=normalized_sort,
            limit=fetch_limit,
            dedup_year_fallback=PUBLICATION_YEAR_DEDUP_FALLBACK,
            year_fallback=year_fallback,
            year_from=publication_year_from,
            year_to=publication_year_to,
            cursor_has_year=cursor_has_year,
            cursor_year=cursor_year,
            cursor_key=cursor_key,
            cursor_doi=cursor_doi,
            title_filter=title_filter,
        )
        # The person and org publication queries share the same parameter set but start from
        # different graph traversal roots, so we select the method but keep the call site uniform.
        pub_method = self.repo.get_person_publications if entity_type == "person" else self.repo.get_org_publications
        raw_rows = pub_method(entity_id, **common)
        # extract_publication_cursor operates on raw rows (before format_publications converts
        # them to Publication models) because it needs the sort_key and year_group fields
        # that are not carried through to the final model.
        return {
            "publications": format_publications(raw_rows),
            "cursor": extract_publication_cursor(raw_rows, fetch_limit - 1, sort=normalized_sort),
        }

    def get_organizations(
        self,
        entity_id: str,
        entity_type: str,
        max_organizations: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_ORGANIZATIONS_SORT,
        name_filter: str | None = None,
    ) -> list[Organization]:
        """Return affiliations or related organizations depending on entity type.

        For a person, returns their affiliations. For an organisation, returns related
        organisations connected via shared members.

        Raises:
            InvalidEntityTypeError: If `entity_type` is unsupported.
            InvalidSortError: If `sort` is not supported.
            InvalidCursorError: If `cursor` cannot be decoded.
            ConnectionsError: If the repository query fails.
        """
        validate_entity_type(entity_type)
        normalized_sort = validate_name_sort(sort)
        cursor_name, cursor_org_id = decode_cursor_pair(cursor, "name", "organization_id")
        org_method = self.repo.get_person_organizations if entity_type == "person" else self.repo.get_org_related_orgs
        rows = org_method(
            entity_id,
            sort=normalized_sort,
            limit=max_organizations,
            cursor_name=cursor_name,
            cursor_org_id=cursor_org_id,
            name_filter=name_filter,
        )
        return format_organizations(rows)

    def get_highlights(self, entity_id: str, entity_type: str) -> HighlightsResponse:
        """Return ranked context entities (organizations and people) for an entity.

        Uses ranked queries ordered by shared-member / shared-publication count so the
        returned set mirrors exactly what the LLM pipeline sees — alphabetical pagination
        would miss the most-connected entities if they fall beyond the page boundary.

        Args:
            entity_id: The entity's root node value.
            entity_type: ``"person"`` or ``"organization"``.

        Returns:
            HighlightsResponse with ``organizations`` and ``people`` lists.

        Raises:
            InvalidEntityTypeError: If ``entity_type`` is unsupported.
        """
        validate_entity_type(entity_type)
        if entity_type == "person":
            org_rows = self.repo.get_person_organizations(
                entity_id,
                sort=DEFAULT_ORGANIZATIONS_SORT,
                limit=20,
                cursor_name=None,
                cursor_org_id=None,
            )
            collab_rows = self.repo.get_person_collaborators_ranked(entity_id, limit=50)
            organizations = format_organizations(org_rows)
            people = [
                Person(author_id=r["author_id"], name=clean_name(r["rawName"]))
                for r in collab_rows
                if r.get("rawName")
            ]
        else:
            org_rows = self.repo.get_org_related_orgs_ranked(entity_id, limit=50)
            member_rows = self.repo.get_org_members(
                entity_id,
                sort=DEFAULT_PEOPLE_SORT,
                limit=50,
                cursor_name=None,
                cursor_author_id=None,
            )
            organizations = [
                Organization(organization_id=r["name"], name=r["name"])
                for r in org_rows
                if r.get("name")
            ]
            people = [
                Person(author_id=m.author_id, name=m.name)
                for m in format_members(member_rows)
            ]
        return HighlightsResponse(organizations=organizations, people=people)

    def get_members(
        self,
        entity_id: str,
        entity_type: str,
        max_members: int,
        cursor: str | None = None,
        sort: NameSort = DEFAULT_PEOPLE_SORT,
        name_filter: str | None = None,
    ) -> list[Member]:
        """Return organization members with keyset pagination semantics.

        Members only exist for organisation entities; returns ``[]`` for persons so
        callers do not need a separate entity-type check.

        Raises:
            InvalidEntityTypeError: If `entity_type` is unsupported.
            InvalidSortError: If `sort` is not supported.
            InvalidCursorError: If `cursor` cannot be decoded.
            ConnectionsError: If the repository query fails.
        """
        validate_entity_type(entity_type)
        if entity_type == "person":
            return []
        normalized_sort = validate_name_sort(sort)
        cursor_name, cursor_author_id = decode_cursor_pair(cursor, "name", "author_id")
        rows = self.repo.get_org_members(
            entity_id,
            sort=normalized_sort,
            limit=max_members,
            cursor_name=cursor_name,
            cursor_author_id=cursor_author_id,
            name_filter=name_filter,
        )
        return format_members(rows)
