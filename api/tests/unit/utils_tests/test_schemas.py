# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import pytest
from pydantic import ValidationError

from app.schemas.ai import EntityRef, PipelineRequest
from app.schemas.connections import Connections, ConnectionsCountsResponse, HighlightsResponse
from app.schemas.connections import CollaboratorsResponse, PublicationsResponse
from app.schemas.entities import AutocompleteSuggestion, Member, Organization, Person, PersonInfo, Suggestions


class TestPerson:
    def test_valid_person(self):
        p = Person(author_id="abc123", name="John Doe")
        assert p.author_id == "abc123"
        assert p.name == "John Doe"

    def test_missing_author_id(self):
        with pytest.raises(ValidationError):
            Person(name="John Doe")

    def test_missing_name(self):
        with pytest.raises(ValidationError):
            Person(author_id="abc123")


class TestOrganization:
    def test_valid_organization(self):
        o = Organization(organization_id="org1", name="Utrecht University")
        assert o.organization_id == "org1"
        assert o.name == "Utrecht University"

    def test_missing_organization_id(self):
        with pytest.raises(ValidationError):
            Organization(name="Utrecht University")

    def test_missing_name(self):
        with pytest.raises(ValidationError):
            Organization(organization_id="abc123")


class TestSuggestions:
    def test_valid_suggestions(self):
        s = Suggestions(
            suggestions=[
                AutocompleteSuggestion(id="p1", type="person", name="John"),
                AutocompleteSuggestion(id="o1", type="organization", name="UU"),
            ],
        )
        assert len(s.suggestions) == 2

    def test_empty_suggestions(self):
        s = Suggestions(suggestions=[])
        assert s.suggestions == []

    def test_serialization(self):
        s = Suggestions(
            suggestions=[AutocompleteSuggestion(id="p1", type="person", name="John")],
        )
        data = s.model_dump()
        assert data["suggestions"][0]["id"] == "p1"
        assert data["suggestions"][0]["type"] == "person"


class TestConnections:
    def test_valid_connections(self):
        c = Connections(
            entity_id="p1",
            entity_type="person",
            collaborators=[Person(author_id="p2", name="Jane")],
            publications=[],
            organizations=[],
            members=[],
        )
        assert c.entity_id == "p1"
        assert len(c.collaborators) == 1

    def test_missing_entity_id(self):
        with pytest.raises(ValidationError):
            Connections(
                entity_type="person",
                collaborators=[],
                publications=[],
                organizations=[],
                members=[],
            )

    def test_with_members(self):
        c = Connections(
            entity_id="o1",
            entity_type="organization",
            collaborators=[],
            publications=[],
            organizations=[],
            members=[Member(author_id="p1", name="John")],
        )
        assert c.members[0].name == "John"


class TestPublication:
    def test_minimal_publication(self):
        from app.schemas.entities import Publication

        p = Publication(doi="10.1/test")
        assert p.doi == "10.1/test"
        assert p.title is None
        assert p.year is None
        assert p.versions is None

    def test_full_publication(self):
        from app.schemas.entities import Publication

        p = Publication(
            doi="10.1/test",
            title="Paper",
            year=2024,
            category="article",
            versions=[{"doi": "10.1/v2", "year": 2023, "category": "preprint"}],
        )
        assert p.versions is not None
        assert len(p.versions) == 1


class TestPipelineRequest:
    def test_year_range_and_topic_optional(self):
        req = PipelineRequest(
            entity=EntityRef(id="p1", type="person", label="A"),
            publication_year_from=2020,
            publication_year_to=2024,
            topic="graphs",
        )
        assert req.publication_year_from == 2020
        assert req.topic == "graphs"

    def test_default_language_is_en(self):
        req = PipelineRequest(entity=EntityRef(id="p1", type="person", label="A"))
        assert req.language == "en"


class TestHighlightsAndCounts:
    def test_highlights_response_shape(self):
        h = HighlightsResponse(
            organizations=[Organization(organization_id="o1", name="Org")],
            people=[Person(author_id="p1", name="Person")],
        )
        assert len(h.organizations) == 1
        assert len(h.people) == 1

    def test_connections_counts_response(self):
        from app.schemas.connections import SectionCount

        c = ConnectionsCountsResponse(
            entity_id="p1",
            entity_type="person",
            collaborators=SectionCount(count=3, capped=False),
            publications=SectionCount(count=10, capped=True),
            organizations=SectionCount(count=1, capped=False),
            members=SectionCount(count=0, capped=False),
        )
        assert c.publications.capped is True


class TestPersonInfo:
    def test_serializes_optional_fields(self):
        info = PersonInfo(
            author_id="p1",
            name="Doe, J.",
            departments=["Dep A"],
            is_uu=False,
            organization="MIT",
            orcid="0000-0001-2345-6789",
            openalex_id="A123",
        )
        data = info.model_dump()
        assert data["is_uu"] is False
        assert data["organization"] == "MIT"
        assert data["orcid"] == "0000-0001-2345-6789"
        assert data["openalex_id"] == "A123"

    def test_uu_defaults_organization_none(self):
        info = PersonInfo(
            author_id="p1",
            name="Doe, J.",
            departments=["Dep X"],
            is_uu=True,
        )
        assert info.organization is None


class TestPaginatedResponses:
    def test_collaborators_response_inherits_page_fields(self):
        resp = CollaboratorsResponse(
            entity_id="p1",
            entity_type="person",
            collaborators=[Person(author_id="a1", name="Alice")],
            cursor="cursor-token",
        )
        data = resp.model_dump()
        assert data["entity_id"] == "p1"
        assert data["entity_type"] == "person"
        assert data["cursor"] == "cursor-token"
        assert data["collaborators"][0]["name"] == "Alice"

    def test_publications_response_lists_publications(self):
        from app.schemas.entities import Publication

        resp = PublicationsResponse(
            entity_id="p1",
            entity_type="person",
            publications=[Publication(doi="10.1/x", title="T")],
        )
        assert resp.publications[0].doi == "10.1/x"


class TestMemberVsPerson:
    def test_member_and_person_share_author_fields(self):
        member = Member(author_id="m1", name="Member One")
        person = Person(author_id="p1", name="Person One")
        assert member.model_dump(exclude_none=True) == {
            "author_id": "m1",
            "name": "Member One",
        }
        assert person.model_dump(exclude_none=True) == {
            "author_id": "p1",
            "name": "Person One",
        }


class TestEntityRef:
    def test_valid_person(self):
        e = EntityRef(id="p1", type="person", label="John Doe")
        assert e.type == "person"

    def test_valid_organization(self):
        e = EntityRef(id="o1", type="organization", label="Utrecht University")
        assert e.type == "organization"

    def test_invalid_type_rejected(self):
        with pytest.raises(ValidationError):
            EntityRef(id="x1", type="unknown", label="Bad")

    def test_missing_fields(self):
        with pytest.raises(ValidationError):
            EntityRef(id="p1")
