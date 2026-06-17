# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Cypher query fragment library and builder functions for connection/publication lookups.

Each constant is a Cypher fragment assembled at call time by the builder functions at the
bottom of this module. Fragments are separated so they can be mixed and matched for person
vs. organisation queries while sharing the same deduplication, cursor, and sort logic.

Cypher parameter names use camelCase (e.g. ``$rootValue``, ``$cursorName``) to match the
Neo4j driver convention; Python-side parameters use snake_case and are mapped in the
repository methods.
"""

from app.repositories.cypher import load as load_cypher
from app.schemas.connections import NameSort, PublicationsSort

PEOPLE_NAME_CANDIDATES = """/*cypher*/
MATCH (personNode)-[:LINKS_TO]-(fullNameNode:RicgraphNode)
WHERE fullNameNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH personNode.value AS author_id, fullNameNode.value AS name,
     CASE
       WHEN fullNameNode.value CONTAINS ',' THEN 3
       WHEN fullNameNode.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
"""

PEOPLE_NAME_SELECTION = """/*cypher*/
ORDER BY author_id, formatScore DESC, size(name) DESC, name ASC
WITH author_id, head(collect(name)) AS rawName
"""

# sortName is the cursor sort key: lowercase, leading quote stripped.
# Stripping leading quotes ensures names like "'t Hart" sort under 't' not "'".
# split(rawName, '#')[0] removes the Ricgraph '#uuid' disambiguation suffix before
# lowercasing so the filter operates on the same clean name the user sees in the UI.
PEOPLE_NAME_SORT_NORMALIZATION = """/*cypher*/
WITH author_id, rawName, toLower(trim(coalesce(split(rawName, '#')[0], ''))) AS baseSortName
WITH author_id, rawName,
     CASE
       WHEN baseSortName STARTS WITH "'" THEN substring(baseSortName, 1)
       ELSE baseSortName
     END AS sortName
"""

PEOPLE_NAME_RESOLUTION = PEOPLE_NAME_CANDIDATES + PEOPLE_NAME_SELECTION + PEOPLE_NAME_SORT_NORMALIZATION

# Anchors the name-candidate pipeline to a specific person-root node by entity_id,
# then runs the shared candidate/selection fragments to return the best display name.
PERSON_LABEL_QUERY = (
    "MATCH (personNode:RicgraphNode {value: $entityId, name: 'person-root'})\n"
    + PEOPLE_NAME_CANDIDATES
    + PEOPLE_NAME_SELECTION
    + "RETURN rawName LIMIT 1"
)

ORGANIZATION_LABEL_QUERY = """/*cypher*/
MATCH (org:RicgraphNode {value: $entityId, category: 'organization'})
RETURN org.value AS name LIMIT 1
"""

PUBLICATIONS_FILTER = """/*cypher*/
WITH DISTINCT publication
WHERE NOT coalesce(publication.category, '') IN $excludeCategories
WITH publication,
     trim(coalesce(publication.comment, '')) AS normalizedTitle,
     toInteger(publication.year) AS publicationYearInt
WHERE (($publicationYearFrom IS NULL AND $publicationYearTo IS NULL)
   OR (
      publicationYearInt IS NOT NULL
      AND ($publicationYearFrom IS NULL OR publicationYearInt >= $publicationYearFrom)
      AND ($publicationYearTo IS NULL OR publicationYearInt <= $publicationYearTo)
   ))
  AND ($titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter))
"""

PUBLICATIONS_DEDUP_KEY = """/*cypher*/
WITH publication, normalizedTitle, coalesce(publicationYearInt, $dedupYearFallback) AS sortYear
WITH publication,
     sortYear,
     CASE
       WHEN normalizedTitle = '' THEN 'doi:' + publication.value
       ELSE 'title:' + toLower(normalizedTitle)
     END AS publicationKey
"""

# Group by publicationKey, sort by year DESC so head() picks the newest DOI as representative.
# All other entries in the group are collected as versions and surfaced in the API response.
PUBLICATIONS_REPRESENTATIVE = """/*cypher*/
ORDER BY publicationKey, sortYear DESC, publication.value ASC
WITH publicationKey, collect({
      doi: publication.value,
      title: publication.comment,
      year: publication.year,
      category: publication.category,
      sortYear: sortYear
    }) AS entries
WITH entries, head(entries) AS representative
"""

# versions is null (not []) when there is only one entry for this publication key,
# so the API response omits the field rather than returning an empty array.
PUBLICATIONS_VERSIONS = """/*cypher*/
WITH representative, entries,
     CASE WHEN size(entries) > 1
          THEN [entry IN entries | {doi: entry.doi, year: entry.year, category: entry.category}]
          ELSE null
     END AS versions
"""

# publicationSortKey: "title:..." for titled pubs, "doi:..." for untitled.
#   Using the same key format as PUBLICATIONS_DEDUP_KEY ensures the cursor sort key
#   is consistent with the grouping key, so pagination never skips or repeats a group.
# representativeYearGroup: 1 if year is present, 0 if missing.
#   The ORDER BY always puts year=1 rows before year=0 rows (DESC), so the cursor
#   must carry this flag to correctly position the next page.
PUBLICATIONS_SORT_FIELDS = """/*cypher*/
WITH representative, versions,
     CASE
       WHEN trim(coalesce(representative.title, '')) = '' THEN 'doi:' + representative.doi
       ELSE 'title:' + toLower(trim(representative.title))
     END AS publicationSortKey,
     coalesce(toInteger(representative.year), $yearFallback) AS representativeSortYear,
     CASE WHEN toInteger(representative.year) IS NOT NULL THEN 1 ELSE 0 END AS representativeYearGroup
"""

# Full deduplication pipeline: groups publications by title (or DOI when untitled),
# selects the newest record as the representative, collects the rest as versions,
# and attaches sort fields for keyset pagination. Produces one row per logical publication.
PUBLICATIONS_DEDUP = (
    PUBLICATIONS_FILTER
    + PUBLICATIONS_DEDUP_KEY
    + PUBLICATIONS_REPRESENTATIVE
    + PUBLICATIONS_VERSIONS
    + PUBLICATIONS_SORT_FIELDS
)

PUBLICATIONS_RETURN = """/*cypher*/
RETURN representative.doi AS doi,
       representative.title AS title,
       representative.year AS year,
       representative.category AS category,
       versions AS versions,
       publicationSortKey AS sort_key,
       representativeYearGroup AS year_group
"""

PERSON_COLLABORATORS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
      -[:LINKS_TO]-(otherPerson:RicgraphNode {name: 'person-root'})
WHERE otherPerson <> rootPerson
  AND NOT coalesce(publication.category, '') IN $excludeCategories
WITH DISTINCT otherPerson AS personNode
"""

ORG_MEMBERS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(personRoot:RicgraphNode {name: 'person-root'})
WITH DISTINCT personRoot AS personNode
"""

PERSON_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
"""

ORG_PUBLICATIONS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(publication:RicgraphNode {name: 'DOI'})
"""

PERSON_ORGANIZATIONS_MATCH = """/*cypher*/
MATCH (rootPerson:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(organization:RicgraphNode {category: 'organization'})
WITH DISTINCT organization
"""

ORG_RELATED_ORGS_MATCH = """/*cypher*/
MATCH (organization:RicgraphNode {value: $entityId})-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(relatedOrganization:RicgraphNode {category: 'organization'})
WHERE relatedOrganization <> organization
WITH DISTINCT relatedOrganization AS organization
"""

# Ranked pipeline queries — loaded from individual .cypher files.
# These are complete standalone queries used by the pipelines to build LLM context.
PERSON_COLLABORATORS_RANKED = load_cypher("ranked_person_collaborators.cypher")
PERSON_COLLAB_ORGANIZATIONS = load_cypher("ranked_person_collab_organizations.cypher")
ORG_RELATED_ORGS_RANKED = load_cypher("ranked_org_related_orgs.cypher")
ORG_EXTERNAL_COLLABORATORS_RANKED = load_cypher("ranked_org_external_collaborators.cypher")

# Profile info for a person-root: departments, faculties, other affiliations, ORCID, OpenAlex.
PERSON_INFO_QUERY = load_cypher("person_info.cypher")

# Person-root organisation values and membership checks for external-partner topic ranking.
PERSON_OWN_ORG_VALUES = load_cypher("person_own_org_values.cypher")
PERSON_IDS_IN_OWN_ORGS = load_cypher("person_ids_in_own_orgs.cypher")


def _name_sort_ascending(sort: NameSort) -> bool:
    """Return whether the provided name sort order is ascending.

    Raises:
        AssertionError: If an unsupported `NameSort` literal reaches this branch.
    """
    if sort == "name_asc":
        return True
    if sort == "name_desc":
        return False
    # All NameSort values are covered above; this branch should never be reached.
    # AssertionError is appropriate here because this is a programming bug, not a runtime error.
    raise AssertionError(f"unexpected NameSort: {sort!r}")


def _assemble(*parts: str) -> str:
    """Strip each Cypher fragment, drop blanks, and join into one query string.

    The trailing newline ensures the final LIMIT clause is on its own line when viewed in logs.

    Args:
        *parts: Cypher fragment strings to assemble.

    Returns:
        Single Cypher query string with each non-empty fragment on its own line.
    """
    return "\n".join(part.strip() for part in parts if part.strip()) + "\n"


def _keyset_cursor(
    sort: NameSort,
    *,
    sort_col: str,
    id_col: str,
    sort_param: str,
    id_param: str,
    prefix_condition: str = "",
) -> str:
    """Generate a Cypher WHERE clause for keyset pagination on name-sorted collections.

    A null cursor param (``$cursorName IS NULL``) matches the first page with no lower bound.
    Both the sort column and the id column are compared so ties in sort value are broken
    deterministically, preventing duplicate or skipped rows across pages.
    ``prefix_condition`` is ANDed before the cursor condition so callers can embed an extra
    filter (e.g. name search) without introducing a second bare WHERE clause.

    Args:
        sort: The name sort direction (``"name_asc"`` or ``"name_desc"``).
        sort_col: Cypher expression for the sort column (e.g. ``"sortName"``).
        id_col: Cypher expression for the unique id tiebreaker (e.g. ``"author_id"``).
        sort_param: Cypher parameter name for the cursor sort value (e.g. ``"$cursorName"``).
        id_param: Cypher parameter name for the cursor id value (e.g. ``"$cursorAuthorId"``).
        prefix_condition: Optional Cypher boolean expression ANDed before the cursor condition.

    Returns:
        Cypher WHERE clause string for keyset pagination.
    """
    op = ">" if _name_sort_ascending(sort) else "<"
    cursor_cond = (
        f"{sort_param} IS NULL\n"
        f"   OR {sort_col} {op} {sort_param}\n"
        f"   OR ({sort_col} = {sort_param} AND {id_col} {op} {id_param})"
    )
    if prefix_condition:
        return f"WHERE ({prefix_condition})\n  AND ({cursor_cond})"
    return f"WHERE {cursor_cond}"


def _keyset_order(sort: NameSort, *, sort_col: str, id_col: str) -> str:
    """Build an ORDER BY clause for a name-sorted keyset query.

    Args:
        sort: The name sort direction (``"name_asc"`` or ``"name_desc"``).
        sort_col: Cypher expression for the primary sort column.
        id_col: Cypher expression for the unique id tiebreaker column.

    Returns:
        Cypher ORDER BY clause string.
    """
    direction = "ASC" if _name_sort_ascending(sort) else "DESC"
    return f"ORDER BY {sort_col} {direction}, {id_col} {direction}"


def _publications_cursor(sort: PublicationsSort) -> str:
    """Build the keyset WHERE clause for publications pagination.

    Raises:
        AssertionError: If an unsupported `PublicationsSort` literal is provided.
    """
    if sort in ("title_asc", "title_desc"):
        return _publications_cursor_title(sort)
    if sort in ("year_asc", "year_desc"):
        return _publications_cursor_year(sort)
    raise AssertionError(f"unexpected PublicationsSort: {sort!r}")


def _publications_cursor_title(sort: PublicationsSort) -> str:
    """Build the keyset WHERE clause for title-sorted publication pagination.

    The year_group tier is evaluated first because ORDER BY always places has-year rows (1)
    before no-year rows (0); without this tier, a cursor at the group boundary would
    incorrectly include rows from the wrong group on the next page.

    Condition order:
        1. No cursor → first page, match everything.
        2. ``year_group < cursor year_group`` → no-year tier; always include.
        3. Same year_group, sort key further in the sort direction → include.
        4. Same year_group, same sort key, DOI tiebreak further → include.

    Args:
        sort: Publication sort direction; must be ``"title_asc"`` or ``"title_desc"``.

    Returns:
        Cypher WHERE clause string for title-keyset pagination.
    """
    op = ">" if sort == "title_asc" else "<"
    return (
        "WHERE $cursorHasYear IS NULL\n"
        "   OR representativeYearGroup < toInteger($cursorHasYear)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND publicationSortKey {op} $cursorKey)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND publicationSortKey = $cursorKey\n"
        f"       AND representative.doi {op} $cursorDoi)"
    )


def _publications_cursor_year(sort: PublicationsSort) -> str:
    """Build the keyset WHERE clause for year-sorted publication pagination.

    Adds a sort-year tier between the year_group tier and the title-key tier.
    Within-year tiebreakers (publicationSortKey, doi) always use ``>`` because
    ``_publications_order`` fixes their direction to ASC regardless of the overall year
    sort direction — so the tiebreak order is always ascending by title/doi.

    Args:
        sort: Publication sort direction; must be ``"year_asc"`` or ``"year_desc"``.

    Returns:
        Cypher WHERE clause string for year-keyset pagination.
    """
    year_op = ">" if sort == "year_asc" else "<"
    return (
        "WHERE $cursorHasYear IS NULL\n"
        "   OR representativeYearGroup < toInteger($cursorHasYear)\n"
        f"   OR (representativeYearGroup = toInteger($cursorHasYear) AND representativeSortYear {year_op} toInteger($cursorYear))\n"
        "   OR (representativeYearGroup = toInteger($cursorHasYear)"
        " AND representativeSortYear = toInteger($cursorYear)\n"
        "       AND publicationSortKey > $cursorKey)\n"
        "   OR (representativeYearGroup = toInteger($cursorHasYear)"
        " AND representativeSortYear = toInteger($cursorYear)\n"
        "       AND publicationSortKey = $cursorKey\n"
        "       AND representative.doi > $cursorDoi)"
    )


def _publications_order(sort: PublicationsSort) -> str:
    """Build ORDER BY for publication result sets, including stable tie-breakers.

    For year sorts, the title and DOI tiebreakers are always ASC so the overall order
    is stable and the cursor conditions (which always use ``>``) remain correct.

    Raises:
        AssertionError: If an unsupported ``PublicationsSort`` literal is provided.
    """
    if sort in ("title_asc", "title_desc"):
        direction = "ASC" if sort == "title_asc" else "DESC"
        return f"ORDER BY representativeYearGroup DESC, publicationSortKey {direction}, representative.doi {direction}"
    if sort in ("year_asc", "year_desc"):
        direction = "ASC" if sort == "year_asc" else "DESC"
        return (
            f"ORDER BY representativeYearGroup DESC, representativeSortYear {direction}, "
            "publicationSortKey ASC, representative.doi ASC"
        )
    raise AssertionError(f"unexpected PublicationsSort: {sort!r}")


def _build_people_query(match_clause: str, sort: NameSort) -> str:
    """Assemble a paginated people query from a match clause and sort direction.

    Args:
        match_clause: Cypher MATCH fragment that produces ``personNode`` rows.
        sort: Name sort direction for cursor and ORDER BY generation.

    Returns:
        Complete Cypher query string for a paginated people list.
    """
    return _assemble(
        match_clause,
        PEOPLE_NAME_RESOLUTION,
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="author_id",
            sort_param="$cursorName",
            id_param="$cursorAuthorId",
            prefix_condition="$nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
        ),
        "RETURN author_id, rawName, sortName AS sort_name",
        _keyset_order(sort, sort_col="sortName", id_col="author_id"),
        "LIMIT $limit",
    )


def _build_publications_query(match_clause: str, sort: PublicationsSort) -> str:
    """Assemble a paginated publications query from a match clause and sort direction.

    Args:
        match_clause: Cypher MATCH fragment that produces ``publication`` rows.
        sort: Publication sort direction for cursor and ORDER BY generation.

    Returns:
        Complete Cypher query string for a paginated publications list.
    """
    return _assemble(
        match_clause,
        PUBLICATIONS_DEDUP,
        _publications_cursor(sort),
        PUBLICATIONS_RETURN,
        _publications_order(sort),
        "LIMIT $limit",
    )


def _build_organizations_query(match_clause: str, sort: NameSort) -> str:
    """Assemble a paginated organizations query from a match clause and sort direction.

    Args:
        match_clause: Cypher MATCH fragment that produces ``organization`` rows.
        sort: Name sort direction for cursor and ORDER BY generation.

    Returns:
        Complete Cypher query string for a paginated organizations list.
    """
    return _assemble(
        match_clause,
        "WITH organization, toLower(split(organization.value, '#')[0]) AS sortName",
        _keyset_cursor(
            sort,
            sort_col="sortName",
            id_col="organization.value",
            sort_param="$cursorName",
            id_param="$cursorOrganizationId",
            prefix_condition="$nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
        ),
        "RETURN organization.value AS organization_id, organization.value AS name",
        _keyset_order(sort, sort_col="sortName", id_col="organization_id"),
        "LIMIT $limit",
    )


def person_collaborators_query(sort: NameSort) -> str:
    """Return a paginated Cypher query for a person's collaborators sorted by ``sort``.

    Args:
        sort: Name sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_people_query(PERSON_COLLABORATORS_MATCH, sort)


def org_members_query(sort: NameSort) -> str:
    """Return a paginated Cypher query for an organization's members sorted by ``sort``.

    Args:
        sort: Name sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_people_query(ORG_MEMBERS_MATCH, sort)


def person_publications_query(sort: PublicationsSort) -> str:
    """Return a paginated Cypher query for a person's publications sorted by ``sort``.

    Args:
        sort: Publication sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_publications_query(PERSON_PUBLICATIONS_MATCH, sort)


def org_publications_query(sort: PublicationsSort) -> str:
    """Return a paginated Cypher query for an organization's publications sorted by ``sort``.

    Args:
        sort: Publication sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_publications_query(ORG_PUBLICATIONS_MATCH, sort)


def person_organizations_query(sort: NameSort) -> str:
    """Return a paginated Cypher query for a person's affiliated organizations sorted by ``sort``.

    Args:
        sort: Name sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_organizations_query(PERSON_ORGANIZATIONS_MATCH, sort)


def org_related_orgs_query(sort: NameSort) -> str:
    """Return a paginated Cypher query for an organization's related organizations sorted by ``sort``.

    Args:
        sort: Name sort direction for the result set.

    Returns:
        Complete Cypher query string.
    """
    return _build_organizations_query(ORG_RELATED_ORGS_MATCH, sort)


_PUBLICATIONS_COUNT_FILTER = """/*cypher*/
WITH DISTINCT publication
WHERE NOT coalesce(publication.category, '') IN $excludeCategories
WITH publication,
     trim(coalesce(publication.comment, '')) AS normalizedTitle,
     toInteger(publication.year) AS publicationYearInt
WHERE ($publicationYearFrom IS NULL AND $publicationYearTo IS NULL)
   OR (
      publicationYearInt IS NOT NULL
      AND ($publicationYearFrom IS NULL OR publicationYearInt >= $publicationYearFrom)
      AND ($publicationYearTo IS NULL OR publicationYearInt <= $publicationYearTo)
   )
WITH publication, normalizedTitle
WHERE $titleFilter IS NULL OR toLower(normalizedTitle) CONTAINS toLower($titleFilter)
"""


def _build_count_query(match_clause: str, distinct_var: str, where_clause: str = "") -> str:
    """Build a cap-then-count Cypher query: LIMIT before count() so Neo4j can short-circuit.

    Args:
        match_clause: Cypher MATCH fragment that produces candidate rows.
        distinct_var: Cypher variable name to count (e.g. ``"organization"``).
        where_clause: Optional Cypher WITH/WHERE fragment to filter before the LIMIT.

    Returns:
        Complete Cypher count query string.
    """
    return _assemble(
        match_clause,
        where_clause,
        f"WITH DISTINCT {distinct_var} LIMIT $countCap",
        f"RETURN count({distinct_var}) AS total",
    )


def person_collaborators_count_query() -> str:
    """Return the Cypher count query for a person's collaborators.

    Returns:
        Complete Cypher count query string accepting ``$rootValue``, ``$excludeCategories``,
        ``$nameFilter``, and ``$countCap`` parameters.
    """
    return _assemble(
        PERSON_COLLABORATORS_MATCH,
        PEOPLE_NAME_RESOLUTION,
        "WHERE $nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
        "WITH DISTINCT author_id LIMIT $countCap",
        "RETURN count(author_id) AS total",
    )


def org_members_count_query() -> str:
    """Return the Cypher count query for an organization's members.

    Returns:
        Complete Cypher count query string accepting ``$entityId``, ``$nameFilter``,
        and ``$countCap`` parameters.
    """
    return _assemble(
        ORG_MEMBERS_MATCH,
        PEOPLE_NAME_RESOLUTION,
        "WHERE $nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
        "WITH DISTINCT author_id LIMIT $countCap",
        "RETURN count(author_id) AS total",
    )


def person_organizations_count_query() -> str:
    """Return the Cypher count query for a person's affiliated organizations.

    Returns:
        Complete Cypher count query string accepting ``$rootValue``, ``$nameFilter``,
        and ``$countCap`` parameters.
    """
    return _build_count_query(
        PERSON_ORGANIZATIONS_MATCH,
        "organization",
        "WITH organization, toLower(split(organization.value, '#')[0]) AS sortName\n"
        "WHERE $nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
    )


def org_related_orgs_count_query() -> str:
    """Return the Cypher count query for an organization's related organizations.

    Returns:
        Complete Cypher count query string accepting ``$entityId``, ``$nameFilter``,
        and ``$countCap`` parameters.
    """
    return _build_count_query(
        ORG_RELATED_ORGS_MATCH,
        "organization",
        "WITH organization, toLower(split(organization.value, '#')[0]) AS sortName\n"
        "WHERE $nameFilter IS NULL OR sortName CONTAINS toLower($nameFilter)",
    )


def person_publications_count_query() -> str:
    """Return the Cypher count query for a person's publications.

    Publication counts ignore title-based dedup; counting by DOI slightly overcounts
    versioned duplicates, which is acceptable for the badge indicator.

    Returns:
        Complete Cypher count query string accepting ``$rootValue``, ``$excludeCategories``,
        ``$publicationYearFrom``, ``$publicationYearTo``, ``$titleFilter``, and ``$countCap``.
    """
    return _assemble(
        PERSON_PUBLICATIONS_MATCH,
        _PUBLICATIONS_COUNT_FILTER,
        "WITH publication LIMIT $countCap",
        "RETURN count(publication) AS total",
    )


def org_publications_count_query() -> str:
    """Return the Cypher count query for an organization's publications.

    Publication counts ignore title-based dedup; counting by DOI slightly overcounts
    versioned duplicates, which is acceptable for the badge indicator.

    Returns:
        Complete Cypher count query string accepting ``$entityId``, ``$excludeCategories``,
        ``$publicationYearFrom``, ``$publicationYearTo``, ``$titleFilter``, and ``$countCap``.
    """
    return _assemble(
        ORG_PUBLICATIONS_MATCH,
        _PUBLICATIONS_COUNT_FILTER,
        "WITH publication LIMIT $countCap",
        "RETURN count(publication) AS total",
    )
