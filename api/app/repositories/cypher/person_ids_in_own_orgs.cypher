// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Among candidate person-roots, return those who link to at least one organisation
// whose value appears in ownOrgValues (i.e. not "external" to that org set).
UNWIND $candidateIds AS cid
MATCH (p:RicgraphNode {name: 'person-root', value: cid})
MATCH (p)-[:LINKS_TO]-(o:RicgraphNode)
WHERE o.category = 'organization' AND o.value IN $ownOrgValues
RETURN DISTINCT p.value AS internal_id
