# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from app.config import settings
from app.prompts import SYSTEM_PROMPT
from app.schemas.ai import EntityRef

# Total context window minus the space reserved for the model's reply = space available for input.
# This is computed once at import time because the settings are fixed for the process lifetime.
INPUT_BUDGET = settings.CHAT_CONTEXT_WINDOW - settings.CHAT_MAX_TOKENS


def tokens(text: str) -> int:
    """Approximate token count using the ~4 chars-per-token heuristic for English text.

    A proper tokeniser would be more accurate but adds a heavyweight dependency for marginal
    gain — the budget is intentionally conservative so overshooting by a few percent is fine.

    Args:
        text: Text to measure.

    Returns:
        Estimated token count as an integer.
    """
    return len(text) // 4


def data_budget(entity: EntityRef, prompt: str) -> int:
    """Calculate how many tokens remain for variable data after fixed prompt overhead.

    Accounts for the system rules, the entity context line, and the user's prompt text.

    Args:
        entity: The entity whose context text contributes to the fixed overhead.
        prompt: The user's pipeline instruction text.

    Returns:
        Remaining token budget for dynamic content (publications, ranked lists, etc.).
    """
    fixed = tokens(SYSTEM_PROMPT) + tokens(entity.context_text()) + tokens(prompt)
    return INPUT_BUDGET - fixed


def fit_publications(pubs_data: list[tuple[str, str]], budget: int) -> list[str]:
    """Fit publication data into the token budget using a two-stage degradation strategy.

    Stage 1: strip abstracts from the least important entries (tail) first, preserving
    core bibliographic data (DOI, title, year) for more entries.
    Stage 2: if stripping all abstracts is still not enough, drop entire entries from the tail.

    Args:
        pubs_data: List of (core_text, abstract_text) tuples ordered most-important first.
        budget: Maximum token budget available for the fitted output.

    Returns:
        List of formatted publication strings that fit within ``budget`` tokens.
    """
    def joined(core: str, abstract: str) -> str:
        return core + ("\n" + abstract if abstract else "")

    def total(data: list[tuple[str, str]]) -> int:
        return sum(tokens(joined(c, a)) for c, a in data)

    if budget <= 0:
        return []
    if total(pubs_data) <= budget:
        return [joined(c, a) for c, a in pubs_data]

    data = list(pubs_data)
    running = total(data)

    # Stage 1: remove abstracts from the tail, tracking the running token count incrementally
    # to avoid recomputing the total on every iteration.
    for i in range(len(data) - 1, -1, -1):
        if data[i][1]:
            running -= tokens(joined(data[i][0], data[i][1])) - tokens(data[i][0])
            data[i] = (data[i][0], "")
            if running <= budget:
                return [joined(c, a) for c, a in data]

    # Stage 2: drop whole entries from the tail until we fit.
    while data and running > budget:
        running -= tokens(data[-1][0])
        data.pop()

    return [joined(c, a) for c, a in data]


def fit_ranked_lines(lines: list[str], budget: int) -> list[str]:
    """Fit ranked-list lines into the token budget using a greedy first-fit strategy.

    Stops at the first line that would push the total over budget, preserving order.

    Args:
        lines: Ranked lines ordered most-important first (collaborators, organisations, etc.).
        budget: Maximum token budget available for the fitted output.

    Returns:
        Prefix of ``lines`` that fits within ``budget`` tokens.
    """
    result, used = [], 0
    for line in lines:
        t = tokens(line)
        if used + t > budget:
            break
        result.append(line)
        used += t
    return result
