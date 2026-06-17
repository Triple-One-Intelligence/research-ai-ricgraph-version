# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

"""Tests for ``scripts.enrich_affiliations`` without importing production fixes.

The script references ``settings`` at module load; inject a mock ``settings`` before
``exec_module`` so we do not change ``enrich_affiliations.py``.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_AFF_PATH = Path(__file__).resolve().parents[3] / "scripts" / "enrich_affiliations.py"


@pytest.fixture(scope="module")
def aff():
    mock_settings = MagicMock(OPENALEX_MAILTO="test@uu.nl")
    spec = importlib.util.spec_from_file_location(
        "enrich_affiliations_under_test", _AFF_PATH
    )
    module = importlib.util.module_from_spec(spec)
    module.settings = mock_settings
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_short_id_strips_url_prefix(aff):
    assert aff._short_id("https://openalex.org/A1234567890") == "A1234567890"
    assert aff._short_id("A999") == "A999"


def test_fetch_batch_maps_institution_name(aff):
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "results": [
            {
                "id": "https://openalex.org/A1",
                "last_known_institutions": [{"display_name": "  Example University  "}],
            }
        ]
    }
    mock_resp.raise_for_status = MagicMock()
    client = MagicMock()
    client.get.return_value = mock_resp
    result = aff._fetch_batch(client, ["https://openalex.org/A1"])
    assert result["A1"] == "Example University"


def test_fetch_batch_empty_institution_omitted(aff):
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "results": [{"id": "https://openalex.org/A2", "last_known_institutions": []}]
    }
    mock_resp.raise_for_status = MagicMock()
    client = MagicMock()
    client.get.return_value = mock_resp
    result = aff._fetch_batch(client, ["A2"])
    assert result == {}
