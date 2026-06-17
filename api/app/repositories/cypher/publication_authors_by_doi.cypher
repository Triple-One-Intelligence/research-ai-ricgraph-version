// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Returns one row per linked author, using the best available display name.
// Uses regular MATCH so publications with no linked person-roots return zero rows.
MATCH (pub:RicgraphNode {name: 'DOI', value: $doi})
MATCH (pub)-[:LINKS_TO]-(root:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(nameNode:RicgraphNode)
WHERE nameNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH root.value AS rootId, nameNode.value AS candidateName,
     CASE WHEN nameNode.value CONTAINS ',' THEN 3
          WHEN nameNode.value CONTAINS ' ' THEN 2
          ELSE 1
     END AS formatScore
ORDER BY rootId, formatScore DESC, size(candidateName) DESC, candidateName ASC
WITH rootId, head(collect(candidateName)) AS rawName
RETURN split(rawName, '#')[0] AS author
