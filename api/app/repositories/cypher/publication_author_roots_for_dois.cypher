// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Batch-resolve person-root ids and display names for authors on many DOIs at once.
UNWIND $dois AS doi
MATCH (pub:RicgraphNode {name: 'DOI', value: doi})
MATCH (pub)-[:LINKS_TO]-(root:RicgraphNode {name: 'person-root'})
MATCH (root)-[:LINKS_TO]-(nameNode:RicgraphNode)
WHERE nameNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH doi, root.value AS author_id, nameNode.value AS candidateName,
     CASE WHEN nameNode.value CONTAINS ',' THEN 3
          WHEN nameNode.value CONTAINS ' ' THEN 2
          ELSE 1
     END AS formatScore
ORDER BY doi, author_id, formatScore DESC, size(candidateName) DESC, candidateName ASC
WITH doi, author_id, head(collect(candidateName)) AS rawName
RETURN doi, author_id, rawName
