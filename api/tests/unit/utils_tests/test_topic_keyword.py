# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for topic keyword normalization used by the topic-experts pipeline."""

from app.pipelines.constants import MAX_TOPIC_KEYWORD_CHARS
from app.utils.topic_keyword import preprocess_topic_keyword


def test_preprocess_collapses_whitespace_and_strips_bullets():
    assert preprocess_topic_keyword("  •  quantum   computing  ") == "quantum computing"


def test_preprocess_truncates_long_input_on_word_boundary():
    long = "word " * 200
    out = preprocess_topic_keyword(long)
    assert len(out) <= MAX_TOPIC_KEYWORD_CHARS
    assert "word" in out


def test_preprocess_empty_string():
    assert preprocess_topic_keyword("") == ""


def test_preprocess_only_punctuation_returns_fallback():
    assert preprocess_topic_keyword("...!!!,,,") == "...!!!,,,"


def test_preprocess_unicode_accented_and_cjk():
    assert preprocess_topic_keyword("café résumé") == "café résumé"
    assert preprocess_topic_keyword("量子コンピューティング") == "量子コンピューティング"
    result = preprocess_topic_keyword("🚀 rocket science")
    assert "rocket science" in result


def test_preprocess_exactly_400_chars_not_truncated():
    topic = "a" * 400
    assert preprocess_topic_keyword(topic) == topic


def test_preprocess_newlines_and_tabs_collapsed():
    assert preprocess_topic_keyword("quantum\n\tcomputing\n") == "quantum computing"
