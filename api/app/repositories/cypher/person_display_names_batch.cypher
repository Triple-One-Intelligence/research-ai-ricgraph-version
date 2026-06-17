// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Resolves the best display name per author id using the same FULL_NAME ranking as connections.
UNWIND $authorIds AS aid
MATCH (personNode:RicgraphNode {value: aid, name: 'person-root'})
      -[:LINKS_TO]-(fullNameNode:RicgraphNode)
WHERE fullNameNode.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH personNode.value AS author_id, fullNameNode.value AS name,
     CASE
       WHEN fullNameNode.value CONTAINS ',' THEN 3
       WHEN fullNameNode.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
ORDER BY author_id, formatScore DESC, size(name) DESC
WITH author_id, head(collect(name)) AS rawName
RETURN author_id, rawName
