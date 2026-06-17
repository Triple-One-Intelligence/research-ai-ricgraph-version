// Returns small profile info for a person-root node:
//   departments  — Pure-sourced current employment units stored by enrich_departments.py.
//                  Empty list when not yet enriched or person has no active Pure associations.
//   orcid        — first linked ORCID node value, if any.
//   openalex_id  — first linked OPENALEX_ID_PERS node value, if any.
MATCH (person:RicgraphNode {value: $entityId, name: 'person-root'})
OPTIONAL MATCH (person)-[:LINKS_TO]-(orcid:RicgraphNode {name: 'ORCID'})
WITH person,
     collect(DISTINCT orcid.value) AS orcids_raw
OPTIONAL MATCH (person)-[:LINKS_TO]-(oa:RicgraphNode {name: 'OPENALEX_ID_PERS'})
WITH person, orcids_raw,
     collect(DISTINCT oa.value) AS openalex_ids_raw
RETURN
  coalesce(person.pure_departments, []) AS departments,
  size(coalesce(person.pure_departments, [])) > 0 AS is_uu,
  person.external_organization AS external_organization,
  [v IN orcids_raw WHERE v IS NOT NULL] AS orcids,
  [v IN openalex_ids_raw WHERE v IS NOT NULL] AS openalex_ids
LIMIT 1
