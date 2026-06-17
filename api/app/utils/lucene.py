# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import re

_LUCENE_SPECIAL = re.compile(r'([+\-&|!(){}\[\]^"~*?:\\/])')


def escape_lucene(term: str) -> str:
    """Escape Lucene special characters in a single query term.

    Args:
        term: A single search token to escape.

    Returns:
        The term with all Lucene special characters backslash-escaped.
    """
    return _LUCENE_SPECIAL.sub(r"\\\1", term)


def build_lucene_query(keywords: list[str]) -> str:
    """Build a Lucene prefix-AND query from a list of keyword tokens.

    Each keyword is escaped and suffixed with ``*`` for prefix matching, then joined
    with ``AND`` so all tokens must appear in the result (e.g. ``"henk* AND boer*"``).

    Args:
        keywords: Lowercased query tokens to combine into a Lucene query.

    Returns:
        Lucene query string suitable for a Neo4j fulltext index search.
    """
    return " AND ".join(f"{escape_lucene(kw)}*" for kw in keywords)


def normalize_query_for_index(user_query: str) -> str:
    """Replace punctuation characters with spaces to match fulltext index tokenization.

    Splits on punctuation the same way the Neo4j fulltext index analyzer tokenises text,
    so keyword tokens align with the indexed values.

    Args:
        user_query: Raw user-entered search string.

    Returns:
        Query string with punctuation replaced by spaces.
    """
    return re.sub(r"[^\w\s]", " ", user_query)
