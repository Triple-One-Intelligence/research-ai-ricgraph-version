# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from typing import TypedDict

from pydantic import BaseModel, Field

from app.schemas.connections import EntityType


# TypedDicts are used for the LLM payload rather than Pydantic models because the payload
# is serialised directly by httpx (json=payload) and never needs validation on the way in.
class LLMMessage(TypedDict):
    role: str
    content: str


class LLMOptions(TypedDict, total=False):
    # num_predict: maximum tokens the model will generate in its reply.
    # num_ctx: total context window size (input + output tokens combined).
    # Remaining fields are per-pipeline sampling presets (see app.config.LLM_OPTS_*)
    # merged into the options dict by the router. total=False marks all keys as optional
    # so callers can build options incrementally without defining every knob.
    num_predict: int
    num_ctx: int
    temperature: float
    top_k: int
    top_p: float
    repeat_penalty: float


class LLMPayload(TypedDict):
    model: str
    messages: list[LLMMessage]
    stream: bool
    options: LLMOptions


class EntityRef(BaseModel):
    """Entity identifier sent by the frontend in the pipeline request body.

    Carries just enough information to identify the entity and seed the LLM context —
    the full graph data is fetched server-side using ``id``.
    """

    id: str
    type: EntityType
    # label is the human-readable display name, used only in the LLM system prompt.
    label: str

    def context_text(self) -> str:
        """One-line entity description prepended to every LLM user prompt."""
        return f"The following user query is related to a {self.type} named '{self.label}'."


class PipelineRequest(BaseModel):
    entity: EntityRef
    language: str = "en"
    # Optional publication-year filter mirroring the right-panel filter on the frontend.
    # Applied to graph queries and vector-search post-filter so the LLM sees only
    # publications that would be visible under the user's current view.
    publication_year_from: int | None = None
    publication_year_to: int | None = None
    # Optional topic the user wants to focus the prompt on (e.g. "machine learning").
    # When set, it is appended to the user prompt so the LLM narrows its answer accordingly.
    topic: str | None = Field(default=None, max_length=200)
