# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for evidence_sources helpers."""

from __future__ import annotations

from app.pipelines.evidence_sources import source_dict_rows_from_vector_hits
from app.pipelines.models import SimilarPublication


def test_source_dict_rows_from_vector_hits_maps_fields():
    hits = [
        SimilarPublication(
            doi="10.1/z",
            title="Z",
            year=2021,
            category="article",
            abstract="abs",
            score=0.42,
        )
    ]
    rows = source_dict_rows_from_vector_hits(hits)
    assert rows == [
        {
            "doi": "10.1/z",
            "title": "Z",
            "year": 2021,
            "category": "article",
            "abstract_present": True,
            "score": 0.42,
        }
    ]


def test_publication_with_no_abstract_marks_abstract_present_false():
    hits = [
        SimilarPublication(
            doi="10.1/no-abs",
            title="No Abstract",
            year=2020,
            category="article",
            abstract=None,
            score=0.8,
        )
    ]
    rows = source_dict_rows_from_vector_hits(hits)
    assert rows[0]["abstract_present"] is False


def test_multiple_hits_preserves_length_and_order():
    hits = [
        SimilarPublication(doi="10.1/a", title="A", year=2023, category="article", abstract="yes", score=0.95),
        SimilarPublication(doi="10.1/b", title="B", year=2022, category="article", abstract=None, score=0.7),
        SimilarPublication(doi="10.1/c", title="C", year=2021, category="article", abstract="ok", score=0.5),
    ]
    rows = source_dict_rows_from_vector_hits(hits)
    assert len(rows) == 3
    assert rows[0]["doi"] == "10.1/a"
    assert rows[1]["doi"] == "10.1/b"
    assert rows[2]["doi"] == "10.1/c"
    assert rows[0]["abstract_present"] is True
    assert rows[1]["abstract_present"] is False
    assert rows[2]["abstract_present"] is True


def test_year_none_preserved_in_row():
    hits = [
        SimilarPublication(
            doi="10.1/x",
            title="Undated",
            year=None,
            category="article",
            abstract=None,
            score=0.5,
        )
    ]
    rows = source_dict_rows_from_vector_hits(hits)
    assert rows[0]["year"] is None


def test_empty_hits_returns_empty_list():
    assert source_dict_rows_from_vector_hits([]) == []
