# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

from scripts import enrich_departments as dept


def test_current_departments_includes_active_association():
    person = {
        "staffOrganisationAssociations": [
            {
                "period": {"endDate": None},
                "organisationalUnit": {"name": {"text": [{"value": "  Physics  "}]}},
            }
        ]
    }
    assert dept._current_departments(person) == ["Physics"]


def test_current_departments_skips_ended_association():
    person = {
        "staffOrganisationAssociations": [
            {
                "period": {"endDate": "2010-01-01"},
                "organisationalUnit": {"name": {"text": [{"value": "Old Dept"}]}},
            }
        ]
    }
    assert dept._current_departments(person) == []


def test_current_departments_empty_person():
    assert dept._current_departments({}) == []
