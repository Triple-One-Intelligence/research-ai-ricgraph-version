// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Top collaborators for LLM context: rank by shared publication count first, keep only the
// top $limit person-roots, then resolve display names. Matching the org external-collaborators
// pattern avoids resolving names for thousands of low-overlap co-authors only to discard them.

MATCH (root:RicgraphNode {value: $rootValue})-[:LINKS_TO]-(pub:RicgraphNode {name: 'DOI'})
      -[:LINKS_TO]-(other:RicgraphNode {name: 'person-root'})
WHERE other <> root
  AND NOT coalesce(pub.category, '') IN $excludeCategories
WITH other, count(DISTINCT pub) AS sharedPubs
ORDER BY sharedPubs DESC, other.value
LIMIT $limit

MATCH (other)-[:LINKS_TO]-(fn:RicgraphNode)
WHERE fn.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH other.value AS author_id, fn.value AS name, sharedPubs,
     CASE
       WHEN fn.value CONTAINS ',' THEN 3
       WHEN fn.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
ORDER BY author_id, formatScore DESC, size(fn.value) DESC
WITH author_id, head(collect(name)) AS rawName, sharedPubs
RETURN author_id, rawName, sharedPubs
ORDER BY sharedPubs DESC, rawName
