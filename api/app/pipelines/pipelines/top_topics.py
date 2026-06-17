# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Top research topics pipeline (top 5).

Section 2 "Top onderzoeksonderwerpen (top 5)": A1 → A2 → A3/A4/A5 → T1 → T2/T3 →
ranked E1 → F-stack. T1 runs over the mining publication pool; ranking is deterministic.
Organisations use a smaller stratified sample for faster T1/T2 on large member graphs.
"""

from __future__ import annotations

from typing import ClassVar

from app.config import settings
from app.pipelines.base import PipelineKind, PipelineRunState
from app.pipelines.constants import PUBLICATION_POOL_LIMIT, TITLES_ONLY_PROMPT_THRESHOLD
from app.pipelines.evidence_sources import source_dict_rows_from_publications_with_abstract
from app.pipelines.pipelines.base_pipeline import BasePipeline
from app.pipelines.ranked_prompt_helpers import finalize_ranked_list_user_prompt
from app.pipelines.topic_mining_runner import mine_ranked_research_topics
from app.pipelines.steps.a_publications import (
    AttachAbstractsToPublications,
    CollectDoiUniverse,
    FetchAbstractsByDoi,
    FetchPublicationsForEntity,
    FormatPublicationRows,
    attach_abstracts_for_evidence_bundle,
    fetch_publications_year_desc_for_request,
)
from app.pipelines.steps.d_budget import (
    ComputeDataBudget,
    FitRankedLinesToBudget,
    WrapRankedSectionWithHeader,
)
from app.pipelines.steps.e_prompt import BuildPipelineUserPrompt
from app.pipelines.steps.t_topic_mining import (
    ExtractTopicsFromPublicationBatches,
    RankResearchTopicsFromExtractions,
)
from app.prompts import LABELS, PIPELINE_PROMPTS, PipelineName
from app.schemas.ai import PipelineRequest
from app.utils.topic_mining import sample_publications_stratified_by_year


class TopResearchTopicsPipeline(BasePipeline):
    """Identify the top 5 research topics via extraction, embedding merge, and ranked output."""

    name: ClassVar[PipelineName] = PipelineName.topResearchTopics
    kind: ClassVar[PipelineKind] = "ranked_list"

    def __init__(self, connections, publications, ai):
        super().__init__(connections, publications, ai)
        # Publication pull, optional abstracts, then T1/T2 over the mining pool.
        self.fetch_publications = FetchPublicationsForEntity(connections)
        self.format_publications = FormatPublicationRows()
        self.collect_dois = CollectDoiUniverse()
        self.fetch_abstracts = FetchAbstractsByDoi(publications)
        self.attach_abstracts = AttachAbstractsToPublications()
        self.extract_topics = ExtractTopicsFromPublicationBatches(ai)
        self.rank_topics = RankResearchTopicsFromExtractions(ai)
        self.compute_budget = ComputeDataBudget()
        self.fit_ranked = FitRankedLinesToBudget()
        self.wrap_section = WrapRankedSectionWithHeader()
        self.build_prompt = BuildPipelineUserPrompt()

    async def build_user_prompt(
        self, req: PipelineRequest, state: PipelineRunState
    ) -> str:
        instruction = PIPELINE_PROMPTS[self.name]
        is_organization = req.entity.type == "organization"
        fetch_limit = (
            settings.TOPIC_MINING_ORG_FETCH_LIMIT
            if is_organization
            else PUBLICATION_POOL_LIMIT
        )
        publications = await fetch_publications_year_desc_for_request(
            fetch_step=self.fetch_publications,
            format_step=self.format_publications,
            req=req,
            limit=fetch_limit,
        )

        sampling_debug: dict[str, int | bool] = {
            "topic_mining_sampled": False,
            "topic_mining_sample_pool_count": len(publications),
            "topic_mining_original_pool_count": len(publications),
        }
        if is_organization and len(publications) > settings.TOPIC_MINING_ORG_POOL_LIMIT:
            publications, sampling_debug = sample_publications_stratified_by_year(
                publications,
                limit=settings.TOPIC_MINING_ORG_POOL_LIMIT,
                year_buckets=settings.TOPIC_MINING_ORG_YEAR_BUCKETS,
            )

        items = await attach_abstracts_for_evidence_bundle(
            publications=publications,
            collect_dois=self.collect_dois,
            fetch_abstracts=self.fetch_abstracts,
            attach_abstracts=self.attach_abstracts,
            titles_only_when_over=TITLES_ONLY_PROMPT_THRESHOLD,
        )

        ranked_lines, topic_debug, _topic_rows = await mine_ranked_research_topics(
            ai=self.ai,
            items=items,
            language=req.language,
            extract_step=self.extract_topics,
            rank_step=self.rank_topics,
            entity_id=req.entity.id,
            entity_type=req.entity.type,
            year_from=req.publication_year_from,
            year_to=req.publication_year_to,
            include_publication_count_in_lines=False,
        )

        evidence_mode = (
            "titles_only"
            if len(items) > TITLES_ONLY_PROMPT_THRESHOLD
            else "titles_and_abstracts"
        )
        state.debug["retrieval_strategy"] = "graph_first_topic_mining"
        state.debug["evidence_mode"] = evidence_mode
        state.debug["topic_mining_pool_count"] = len(items)
        state.debug.update(sampling_debug)
        state.debug.update(topic_debug)
        # Sources align with T1 document indices (mining pool, year_desc order).
        state.sources = source_dict_rows_from_publications_with_abstract(items)

        return await finalize_ranked_list_user_prompt(
            req=req,
            state=state,
            instruction=instruction,
            lines=ranked_lines,
            section_label=LABELS.section_research_topics_ranked,
            fallback_when_empty=LABELS.fallback_no_research_topics,
            compute_budget=self.compute_budget,
            fit_ranked=self.fit_ranked,
            wrap_section=self.wrap_section,
            build_prompt=self.build_prompt,
            retrieval_strategy="graph_first_topic_mining",
        )
