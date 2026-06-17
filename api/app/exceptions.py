# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

class ConnectionsError(Exception):
    """Raised when a Neo4j query in the connections domain fails unexpectedly."""


class PublicationsError(Exception):
    """Raised when a Neo4j query in the publications domain fails unexpectedly."""


class InvalidEntityTypeError(ValueError):
    """Raised when an unsupported entity type is provided; carries a human-readable message for 400 responses."""


class InvalidCursorError(ValueError):
    """Raised when a pagination cursor cannot be decoded; carries a human-readable message for 400 responses."""


class InvalidSortError(ValueError):
    """Raised when an unsupported sort field is provided; carries a human-readable message for 400 responses."""


class InvalidQueryError(ValueError):
    """Raised when a search query fails validation; carries a human-readable message for 400 responses."""


class AIServiceError(Exception):
    """Base class for all AI service errors."""


class AIServiceConnectionError(AIServiceError):
    """Raised when the AI service is unreachable (network failure)."""


class AIServiceResponseError(AIServiceError):
    """Raised when the AI service replied with an error status or unexpected payload."""


class AutocompleteError(Exception):
    """Raised when a Neo4j query in the autocomplete domain fails unexpectedly."""
