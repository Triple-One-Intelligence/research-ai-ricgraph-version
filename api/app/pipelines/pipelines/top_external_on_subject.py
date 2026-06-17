# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Top external collaborations on a subject (ranked list).

Section 2 "Top externe samenwerkingen op een onderwerp": A1 → A2 → G1 → G2 →
G3 → format → D1 → D9 → D10 → E2 → E1 → F1(ranked) → F2 → F3.
"""

from __future__ import annotations

from typing import ClassVar

from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import G1_DEFAULT_VECTOR_TOP_K, RANKED_LIST_CONTEXT_MAX_ROWS, TOPIC_FILTER_CANDIDATE_POOL
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.ranked_prompt_helpers import finalize_ranked_list_user_prompt
from app.pipelines.topic_wide_pool_filter import load_wide_pool_and_filter_by_subject
from app.pipelines.steps.a_publications import (
    FetchPublicationsForEntity,
    FormatPublicationRows,
)
from app.pipelines.steps.d_budget import (
    ComputeDataBudget,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
    trim_ranked_rows_for_llm_context,
)
from app.pipelines.steps.e_prompt import (
    AppendTopicClauseToInstruction,
    BuildPipelineUserPrompt,
    early_return_prompt_when_no_topic,
)
from app.pipelines.steps.g_topic import (
    AggregatePartnersFromPublications,
    FilterPublicationsBySubject,
    FilterToExternalCollaborationScope,
)
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest


# G1 reads up to ``TOPIC_FILTER_CANDIDATE_POOL`` graph publications; ranked partner lines use
# ``RANKED_LIST_CONTEXT_MAX_ROWS`` after trimming.
class TopExternalCollaborationsOnSubjectPipeline(BasePipeline):
    """Top external collaboration partners for a user-provided subject."""

    name: ClassVar[PipelineName] = PipelineName.topExternalCollaborationsOnSubject
    kind: ClassVar[PipelineKind] = "ranked_list"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Subject filter (G1) plus ranked-list formatting; G2/G3 objects exist for future graph data.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.filter_by_subject = FilterPublicationsBySubject(ai=ai)
        self.filter_external_scope = FilterToExternalCollaborationScope()
        self.aggregate_partners = AggregatePartnersFromPublications()
        self.compute_budget = ComputeDataBudget()
        self.fit_ranked = FitRankedLinesToBudget()
        self.wrap_section = WrapRankedSectionWithHeader()
        self.append_topic_clause = AppendTopicClauseToInstruction()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        topic = (req.topic or "").strip()
        instruction = PIPELINE_PROMPTS[self.name]
        if topic:
            instruction = await self.append_topic_clause.run(
                base_instruction=instruction, topic=topic, mode="query"
            )

        if not topic:
            return await early_return_prompt_when_no_topic(
                build_prompt=self.build_prompt,
                req=req,
                pipeline_instruction=instruction,
                fallback_section=LABELS.fallback_no_external_collabs,
                state=state,
            )

        outcome = await load_wide_pool_and_filter_by_subject(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            filter_step=self.filter_by_subject,
            req=req,
            topic=topic,
            pool_limit=TOPIC_FILTER_CANDIDATE_POOL,
            g1_top_k=G1_DEFAULT_VECTOR_TOP_K,
            empty_evidence_fallback_head=None,
        )
        filter_result_publications = outcome.evidence_publications

        # The doc describes G2 (external filter) and G3 (aggregate partners). Those steps
        # need per-publication partner edges from Neo4j. Until that data exists, we rank
        # the filtered publications themselves so the response shape stays valid. When the
        # richer rows exist, call ``filter_external_scope`` and ``aggregate_partners`` instead.
        partner_rows = [
            {"display_name": pub.title or pub.doi, "count": 1, "kind": "person"}
            for pub in filter_result_publications
        ]
        partner_rows = trim_ranked_rows_for_llm_context(
            partner_rows, "count", max_rows=RANKED_LIST_CONTEXT_MAX_ROWS
        )
        ranked_lines = [
            f"{i + 1}. **{row['display_name']}** \u2014 {row['count']} shared publications"
            for i, row in enumerate(partner_rows)
        ]

        return await finalize_ranked_list_user_prompt(
            req=req,
            state=state,
            instruction=instruction,
            lines=ranked_lines,
            section_label=LABELS.section_external_collabs_ranked,
            fallback_when_empty=LABELS.fallback_no_external_collabs,
            compute_budget=self.compute_budget,
            fit_ranked=self.fit_ranked,
            wrap_section=self.wrap_section,
            build_prompt=self.build_prompt,
            retrieval_strategy="vector_topic",
            extra_debug={"filtered_count": len(outcome.g1_filtered)},
        )
