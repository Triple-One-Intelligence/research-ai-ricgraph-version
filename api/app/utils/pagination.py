# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Keyset (seek) pagination helpers for Neo4j result pages.

Instead of SKIP/OFFSET (which forces Neo4j to scan all preceding rows), each page
passes the sort key and unique id of the last item it saw. The next query's WHERE
clause continues from that position, keeping query time constant regardless of depth.

Cursors are base64url-encoded JSON dicts so they are opaque and URL-safe for clients.
Padding characters (``=``) are stripped on encode and restored on decode.
"""

import base64
import json
from typing import Any, TypeVar

from app.exceptions import InvalidCursorError
from app.schemas.connections import (
    DEFAULT_PUBLICATIONS_SORT,
    PUBLICATION_YEAR_MISSING_FALLBACK_ASC,
    PUBLICATION_YEAR_MISSING_FALLBACK_DESC,
    PUBLICATIONS_SORT_USES_YEAR_CURSOR,
    PublicationsSort,
)
from app.schemas.entities import Organization


def encode_cursor(payload: dict[str, Any]) -> str:
    """Encode a cursor payload dict as a base64url string (no padding).

    Args:
        payload: Dict of cursor field names to string values.

    Returns:
        URL-safe base64-encoded JSON string with ``=`` padding stripped.
    """
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8").rstrip("=")


def decode_cursor(cursor: str | None, required_keys: tuple[str, ...]) -> dict[str, str]:
    """Decode and validate an opaque cursor payload.

    Returns an empty dict for a None/empty cursor, representing the first page.

    Args:
        cursor: Base64url-encoded cursor string from the client, or None.
        required_keys: Keys that must exist and contain non-empty string values.

    Returns:
        Dict of decoded cursor field values; empty dict on the first page.

    Raises:
        InvalidCursorError: If decoding fails or required fields are missing/invalid.
    """
    if not cursor:
        return {}
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode((cursor + padding).encode("utf-8")).decode("utf-8")
        payload = json.loads(decoded)
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidCursorError("Invalid pagination cursor") from exc
    if not isinstance(payload, dict):
        raise InvalidCursorError("Invalid pagination cursor")
    values: dict[str, str] = {}
    for key in required_keys:
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            raise InvalidCursorError("Invalid pagination cursor")
        values[key] = value
    return values


def decode_cursor_pair(
    cursor: str | None,
    first_key: str,
    second_key: str,
) -> tuple[str | None, str | None]:
    """Decode a two-key cursor and return both values.

    Returns ``(None, None)`` on a first-page request; the Cypher WHERE clause
    interprets IS NULL as "no cursor constraint" and returns from the start of the sort.

    Args:
        cursor: Base64url-encoded cursor string, or None for the first page.
        first_key: Name of the first cursor field (typically the sort key).
        second_key: Name of the second cursor field (typically the unique id tiebreaker).

    Returns:
        Tuple of (first_value, second_value); each is None on the first page.

    Raises:
        InvalidCursorError: If the cursor is present but malformed or missing required fields.
    """
    payload = decode_cursor(cursor, (first_key, second_key))
    return payload.get(first_key), payload.get(second_key)


def decode_publication_cursor(
    cursor: str | None,
    sort: PublicationsSort,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Decode a publication keyset cursor for the given sort mode.

    Publications use a more complex cursor than people/orgs because the sort order can be
    year-based or title-based, and both must handle publications without a year cleanly.

    Args:
        cursor: Base64url-encoded publication cursor string, or None for the first page.
        sort: The active publication sort mode; determines which cursor fields are required.

    Returns:
        Tuple of (sort_has_year, sort_year, sort_key, doi).
        ``sort_has_year`` is ``"1"`` or ``"0"`` — whether the last item had a parseable year.
        ``sort_year`` is only populated for year-based sorts; None for title sorts.
        Each value is None on the first page.

    Raises:
        InvalidCursorError: If the cursor is present but malformed or missing required fields.
    """
    if sort in PUBLICATIONS_SORT_USES_YEAR_CURSOR:
        payload = decode_cursor(cursor, ("sort_has_year", "sort_year", "sort_key", "doi"))
        return (
            payload.get("sort_has_year"),
            payload.get("sort_year"),
            payload.get("sort_key"),
            payload.get("doi"),
        )
    payload = decode_cursor(cursor, ("sort_has_year", "sort_key", "doi"))
    return (
        payload.get("sort_has_year"),
        None,
        payload.get("sort_key"),
        payload.get("doi"),
    )


def parse_year(raw: Any) -> int | None:
    """Parse a year value from a raw Neo4j row field.

    Guards against bool (a subclass of int in Python) to avoid treating True as 1 or
    False as 0, which would produce nonsense year values.

    Args:
        raw: Raw year value from a Neo4j result; may be int, str, bool, or None.

    Returns:
        Integer year, or None for non-parseable or absent values.
    """
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return int(raw)
        except ValueError:
            return None
    return None


def extract_people_cursor(people: list[Any], limit: int) -> str | None:
    """Return a keyset cursor for the next page of a people list, or None when exhausted.

    Receives already-formatted model instances; checks ``len > limit`` because the caller
    fetches ``limit + 1`` items and the extra item is the "has next page" signal.
    Uses ``sort_name`` in preference to ``name`` because it is the key Cypher actually sorts
    on (lowercased, comma-stripped) — using the display name would cause the WHERE clause to
    miss rows that sort differently than they display.

    Args:
        people: List of Person or Member models (may include an extra sentinel item).
        limit: Requested page size; the cursor points to the item at index ``limit - 1``.

    Returns:
        Encoded cursor string, or None when the list is shorter than or equal to ``limit``.
    """
    if not people or len(people) <= limit or limit < 1:
        return None
    last = people[limit - 1]
    if not isinstance(last.author_id, str) or not last.author_id:
        return None
    name = last.sort_name if isinstance(last.sort_name, str) and last.sort_name else last.name
    if not isinstance(name, str) or not name.strip():
        return None
    return encode_cursor({"name": name, "author_id": last.author_id})


def extract_organization_cursor(organizations: list[Organization], limit: int) -> str | None:
    """Return a keyset cursor for the next page of an organizations list, or None when exhausted.

    Name is lowercased to match the ``sortName`` computed by Cypher (``toLower``).

    Args:
        organizations: List of Organization models (may include an extra sentinel item).
        limit: Requested page size; the cursor points to the item at index ``limit - 1``.

    Returns:
        Encoded cursor string, or None when the list is shorter than or equal to ``limit``.
    """
    if not organizations or len(organizations) <= limit or limit < 1:
        return None
    last = organizations[limit - 1]
    if not isinstance(last.organization_id, str) or not last.organization_id:
        return None
    if not isinstance(last.name, str) or not last.name.strip():
        return None
    return encode_cursor({"name": last.name.lower(), "organization_id": last.organization_id})


def extract_publication_cursor(
    rows: list[dict[str, Any]],
    limit: int,
    sort: PublicationsSort = DEFAULT_PUBLICATIONS_SORT,
) -> str | None:
    """Return a keyset cursor for the next page of a publications list, or None when exhausted.

    Operates on raw Cypher rows (before ``format_publications`` converts them to Publication
    models) because it needs ``sort_key`` and ``year_group``, which are internal sort fields
    not exposed in the public Publication schema.

    ``year_group`` is 1 when the publication has a parseable year, 0 otherwise. The Cypher
    ORDER BY always puts has-year items before no-year items, so the cursor must carry this
    flag to correctly position the next page when crossing the year/no-year boundary.

    Args:
        rows: Raw Cypher publication rows (may include an extra sentinel item).
        limit: Requested page size; the cursor points to the row at index ``limit - 1``.
        sort: The active publication sort mode; determines which cursor fields are encoded.

    Returns:
        Encoded cursor string, or None when the list is shorter than or equal to ``limit``.
    """
    if not rows or len(rows) <= limit or limit < 1:
        return None
    last_row = rows[limit - 1]
    doi = last_row.get("doi")
    if not isinstance(doi, str) or not doi:
        return None
    raw_sort_key = last_row.get("sort_key")
    if not isinstance(raw_sort_key, str):
        return None
    sort_key = raw_sort_key.strip()
    if not sort_key:
        return None
    raw_yg = last_row.get("year_group")
    if raw_yg is None:
        return None
    has_year = "1" if raw_yg == 1 else "0"
    if sort in PUBLICATIONS_SORT_USES_YEAR_CURSOR:
        # Fall back to the sentinel value if the year is missing so the cursor stays
        # consistent with how Cypher sorted this row in the first place.
        sort_year = parse_year(last_row.get("year"))
        if sort_year is None:
            sort_year = (
                PUBLICATION_YEAR_MISSING_FALLBACK_DESC if sort == "year_desc" else PUBLICATION_YEAR_MISSING_FALLBACK_ASC
            )
        return encode_cursor(
            {
                "sort_has_year": has_year,
                "sort_year": str(sort_year),
                "sort_key": sort_key,
                "doi": doi,
            }
        )
    return encode_cursor({"sort_has_year": has_year, "sort_key": sort_key, "doi": doi})


T = TypeVar("T")


def trim_page(items: list[T], limit: int) -> list[T]:
    """Slice the over-fetched list back to the requested page size.

    The extra item is intentionally left in the list until after cursor extraction —
    its presence is what signals that another page exists.

    Args:
        items: Over-fetched list containing up to ``limit + 1`` items.
        limit: Requested page size to trim to.

    Returns:
        First ``limit`` items, or an empty list when ``limit < 1``.
    """
    if limit < 1:
        return []
    return items[:limit]
