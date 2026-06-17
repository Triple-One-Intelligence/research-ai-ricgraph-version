# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import Any

from app.schemas.entities import Member, Organization, Person, Publication
from app.utils.pagination import parse_year


def clean_name(raw: str | None) -> str:
    """Strip Ricgraph '#uuid' disambiguation suffix and stray leading commas from a name.

    Raw graph node values can contain a ``#uuid`` suffix added by Ricgraph when multiple
    entities share the same name. Leading commas appear in some legacy ``Lastname, Firstname``
    entries stored with a stray comma.

    Args:
        raw: Raw name string from a Neo4j result row, or None.

    Returns:
        Cleaned display name string, or an empty string for blank/missing input.
    """
    if not raw:
        return ""
    name = raw.split("#")[0].strip()
    return name[1:].strip() if name.startswith(",") else name


def authors_by_doi_from_author_root_rows(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Aggregate ``find_author_roots_for_dois`` rows into deduplicated names per DOI."""
    by_doi: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for row in rows:
        doi = row.get("doi")
        if not doi:
            continue
        name = clean_name(row.get("rawName"))
        if not name:
            continue
        if doi not in by_doi:
            by_doi[doi] = []
            seen[doi] = set()
        key = name.casefold()
        if key in seen[doi]:
            continue
        seen[doi].add(key)
        by_doi[doi].append(name)
    return by_doi


def clean_title(raw: Any) -> str | None:
    """Normalize a publication title from the ``comment`` graph property.

    Neo4j can return ``comment`` as a list when a node has multiple values for the same
    property; take the first non-empty string in that case.

    Args:
        raw: Raw title value from a Neo4j result row; may be a string, list, or None.

    Returns:
        Stripped title string, or None for blank/missing values so the frontend can
        distinguish "no title" from an empty title.
    """
    if raw is None:
        return None
    if isinstance(raw, list):
        if not raw:
            return None
        first = raw[0]
        return first.strip() or None if isinstance(first, str) else None
    if isinstance(raw, str):
        return raw.strip() or None
    return None


def _normalize_versions(raw_versions: Any) -> list[dict[str, Any]] | None:
    """Normalize version entries from a publication result row.

    Drops entries without a usable DOI since they cannot be linked or used for abstract
    lookup. Returns None rather than ``[]`` when no valid versions exist so the Publication
    model omits the field entirely in the JSON response.

    Args:
        raw_versions: Raw versions value from a Neo4j result row; expected to be a list of dicts.

    Returns:
        List of normalized version dicts, or None when no valid versions are found.
    """
    if not isinstance(raw_versions, list):
        return None
    versions: list[dict[str, Any]] = []
    for version in raw_versions:
        if not isinstance(version, dict):
            continue
        doi = version.get("doi")
        if not isinstance(doi, str) or not doi.strip():
            continue
        versions.append(
            {
                "doi": doi.strip(),
                "year": parse_year(version.get("year")),
                "category": version.get("category"),
            }
        )
    return versions or None


def format_people(rows: list[dict[str, Any]]) -> list[Person]:
    """Convert raw Cypher person rows to Person models.

    ``sort_name`` is passed through from the Cypher row and stored on the model so cursor
    extraction can read the exact sort key Cypher used, without recomputing it. It is
    excluded from serialisation (see the Person schema) so it never reaches the client.

    Args:
        rows: Raw result rows with ``author_id``, ``rawName``, and ``sort_name`` fields.

    Returns:
        List of Person model instances.
    """
    result = []
    for row in rows:
        name = clean_name(row.get("rawName"))
        raw_sort_name = row.get("sort_name")
        sort_name = raw_sort_name if isinstance(raw_sort_name, str) else None
        result.append(Person(author_id=row["author_id"], name=name, sort_name=sort_name))
    return result


def format_members(rows: list[dict[str, Any]]) -> list[Member]:
    """Convert raw Cypher member rows to Member models.

    Args:
        rows: Raw result rows with ``author_id``, ``rawName``, and ``sort_name`` fields.

    Returns:
        List of Member model instances.
    """
    result = []
    for row in rows:
        name = clean_name(row.get("rawName"))
        raw_sort_name = row.get("sort_name")
        sort_name = raw_sort_name if isinstance(raw_sort_name, str) else None
        result.append(Member(author_id=row["author_id"], name=name, sort_name=sort_name))
    return result


def format_organizations(rows: list[dict[str, Any]]) -> list[Organization]:
    """Convert raw Cypher organization rows to Organization models.

    Args:
        rows: Raw result rows with ``organization_id`` and ``name`` fields.

    Returns:
        List of Organization model instances.
    """
    return [Organization(organization_id=row["organization_id"], name=row["name"]) for row in rows]


def format_publications(rows: list[dict[str, Any]]) -> list[Publication]:
    """Convert raw Cypher publication rows to Publication models.

    Args:
        rows: Raw result rows with ``doi``, ``title``, ``year``, ``category``,
            and optional ``versions`` fields.

    Returns:
        List of Publication model instances.
    """
    return [
        Publication(
            doi=row["doi"],
            title=clean_title(row.get("title")),
            year=parse_year(row.get("year")),
            category=row.get("category"),
            versions=_normalize_versions(row.get("versions")),
        )
        for row in rows
    ]
