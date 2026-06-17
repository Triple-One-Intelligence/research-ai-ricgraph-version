// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Organisation node values linked from a person-root (same pattern as ranked_person_collab_organizations).
MATCH (root:RicgraphNode {value: $personId, name: 'person-root'})
OPTIONAL MATCH (root)-[:LINKS_TO]-(own_org:RicgraphNode {category: 'organization'})
WITH collect(DISTINCT own_org.value) AS vals
RETURN [v IN vals WHERE v IS NOT NULL] AS own_org_values
