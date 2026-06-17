# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for topic-experts aggregation helpers."""

from app.utils.topic_experts import (
    affiliations_by_author_rows,
    aggregate_topic_experts_for_payload,
    build_topic_experts_prose_stream,
    escape_markdown_inline,
    prioritize_context_org_affiliations,
)


def test_prioritize_context_org_affiliations():
    affs = [
        {"organization_id": "b", "name": "B"},
        {"organization_id": "ctx", "name": "Home"},
    ]
    ordered = prioritize_context_org_affiliations(affs, "ctx")
    assert ordered[0]["organization_id"] == "ctx"


def test_aggregate_topic_experts_ranking_and_evidence_cap():
    edges = [
        {"author_id": "a1", "doi": "10.1/a", "score": 0.9, "title": "T1"},
        {"author_id": "a1", "doi": "10.1/b", "score": 0.5, "title": "T2"},
        {"author_id": "a2", "doi": "10.1/c", "score": 0.95, "title": "T3"},
    ]
    names = {"a1": "Alice", "a2": "Bob"}
    affs = {"a1": [{"organization_id": "o1", "name": "Org1"}]}
    experts = aggregate_topic_experts_for_payload(
        edges,
        names,
        affs,
        max_experts=10,
        max_evidence=1,
        context_organization_id="o1",
    )
    assert len(experts) == 2
    assert experts[0]["author_id"] == "a2"
    assert len(experts[0]["evidence"]) == 1


def test_escape_markdown_inline_escapes_special_chars():
    assert escape_markdown_inline("a[b]*c") == r"a\[b\]\*c"


def test_build_topic_experts_prose_stream_dedupes_doi_across_experts():
    experts = [
        {
            "author_id": "p1",
            "name": "Alice",
            "evidence": [{"doi": "10.1/shared", "title": "Shared paper"}],
        },
        {
            "author_id": "p2",
            "name": "Bob",
            "evidence": [
                {"doi": "10.1/shared", "title": "Shared paper"},
                {"doi": "10.1/other", "title": "Other"},
            ],
        },
    ]
    sources, mentions, body = build_topic_experts_prose_stream(
        experts,
        keyword="ml",
        language="en",
    )
    assert len(sources) == 2
    assert {s["n"] for s in sources} == {1, 2}
    assert body.count("[1]") == 2
    assert body.count("[2]") == 1
    assert len(mentions) == 2
    assert mentions[0]["id"] == "p1"
    assert mentions[1]["id"] == "p2"


# --- affiliations_by_author_rows ---


def test_affiliations_by_author_rows_groups_and_deduplicates():
    rows = [
        {"author_id": "a1", "organization_id": "o1", "name": "Org A"},
        {"author_id": "a1", "organization_id": "o2", "name": "Org B"},
        {"author_id": "a1", "organization_id": "o1", "name": "Org A"},  # duplicate
        {"author_id": "a2", "organization_id": "o3", "name": "Org C"},
    ]
    result = affiliations_by_author_rows(rows)
    assert set(result.keys()) == {"a1", "a2"}
    assert len(result["a1"]) == 2
    assert result["a1"][0] == {"organization_id": "o1", "name": "Org A"}
    assert result["a1"][1] == {"organization_id": "o2", "name": "Org B"}
    assert result["a2"] == [{"organization_id": "o3", "name": "Org C"}]


def test_affiliations_by_author_rows_empty():
    assert affiliations_by_author_rows([]) == {}


# --- build_topic_experts_prose_stream edge cases ---


def test_build_topic_experts_prose_stream_empty_experts_en():
    sources, mentions, body = build_topic_experts_prose_stream(
        [], keyword="ml", language="en"
    )
    assert sources == []
    assert mentions == []
    assert "No matching publications" in body


def test_build_topic_experts_prose_stream_empty_experts_nl():
    sources, mentions, body = build_topic_experts_prose_stream(
        [], keyword="ml", language="nl"
    )
    assert sources == []
    assert mentions == []
    assert "geen passende publicaties" in body


def test_build_topic_experts_prose_stream_evidence_without_doi_skipped():
    experts = [
        {
            "author_id": "p1",
            "name": "Alice",
            "evidence": [
                {"doi": "", "title": "No DOI paper"},
                {"doi": "10.1/real", "title": "Real paper"},
            ],
        },
    ]
    sources, mentions, body = build_topic_experts_prose_stream(
        experts, keyword="ai", language="en"
    )
    assert len(sources) == 1
    assert sources[0]["doi"] == "10.1/real"
    assert "No DOI paper" not in body


def test_build_topic_experts_prose_stream_expert_with_no_valid_evidence_skipped():
    experts = [
        {
            "author_id": "p1",
            "name": "Ghost",
            "evidence": [{"doi": "", "title": "No DOI"}],
        },
        {
            "author_id": "p2",
            "name": "Alice",
            "evidence": [{"doi": "10.1/a", "title": "Paper"}],
        },
    ]
    sources, mentions, body = build_topic_experts_prose_stream(
        experts, keyword="ai", language="en"
    )
    assert "Ghost" not in body
    assert "Alice" in body


def test_build_topic_experts_prose_stream_markdown_escaped_in_title():
    experts = [
        {
            "author_id": "p1",
            "name": "Test[er]",
            "evidence": [{"doi": "10.1/a", "title": "A *special* [paper]"}],
        },
    ]
    _, _, body = build_topic_experts_prose_stream(
        experts, keyword="ai", language="en"
    )
    assert r"Test\[er\]" in body
    assert r"\*special\*" in body
    assert r"\[paper\]" in body


def test_aggregate_tied_scores_stable_order():
    edges = [
        {"author_id": "a1", "doi": "10.1/a", "score": 0.9, "title": "T1"},
        {"author_id": "a2", "doi": "10.1/b", "score": 0.9, "title": "T2"},
    ]
    names = {"a1": "Alice", "a2": "Bob"}
    experts = aggregate_topic_experts_for_payload(
        edges, names, {}, max_experts=10, max_evidence=5, context_organization_id=None
    )
    assert len(experts) == 2
    assert {e["author_id"] for e in experts} == {"a1", "a2"}


def test_prioritize_context_org_absent_leaves_order():
    affs = [{"organization_id": "b", "name": "B"}, {"organization_id": "a", "name": "A"}]
    ordered = prioritize_context_org_affiliations(affs, "missing")
    assert ordered[0]["organization_id"] == "b"


def test_max_experts_zero_returns_empty():
    edges = [{"author_id": "a1", "doi": "10.1/a", "score": 0.9, "title": "T"}]
    experts = aggregate_topic_experts_for_payload(
        edges, {"a1": "A"}, {}, max_experts=0, max_evidence=5, context_organization_id=None
    )
    assert experts == []
