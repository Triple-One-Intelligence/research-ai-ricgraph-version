// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// External collaborators: people who have co-authored with members of the given
// organisation but are not themselves members. Ranked by number of shared publications.
//
// Rewritten for performance against big orgs (Utrecht: 50k members × 30 DOIs × 5
// co-authors ≈ 7.5M paths in the original shape, which exhausted the connection).
// Two structural wins:
//   1. Collapse member → DOI to a DISTINCT publication set up front, so the second
//      fan-out to external authors runs over ~67k unique pubs instead of 1.6M
//      member-pub paths.
//   2. Apply the LIMIT before name resolution, so only the top-K person-roots walk
//      to their FULL_NAME nodes — the old query resolved every external co-author
//      (potentially tens of thousands of rows) only to discard all but 15.
MATCH (org:RicgraphNode {value: $entityId})-[:LINKS_TO]-(:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(pub:RicgraphNode {name: 'DOI'})
WHERE NOT coalesce(pub.category, '') IN $excludeCategories
WITH org, collect(DISTINCT pub) AS orgPubs
UNWIND orgPubs AS pub

MATCH (pub)-[:LINKS_TO]-(other:RicgraphNode {name: 'person-root'})
WHERE NOT (org)-[:LINKS_TO]-(other)
WITH other, count(DISTINCT pub) AS sharedPubs
// Rank + limit before name resolution — the biggest win is here. Older query shape
// resolved names for every external co-author, not just the top K.
ORDER BY sharedPubs DESC, other.value
LIMIT $limit

MATCH (other)-[:LINKS_TO]-(fn:RicgraphNode)
WHERE fn.name IN ['FULL_NAME', 'FULL_NAME_ASCII']
WITH other, sharedPubs, fn.value AS name,
     CASE
       WHEN fn.value CONTAINS ',' THEN 3
       WHEN fn.value CONTAINS ' ' THEN 2
       ELSE 1
     END AS formatScore
ORDER BY other.value, formatScore DESC, size(fn.value) DESC
WITH other.value AS author_id, head(collect(name)) AS rawName, sharedPubs
RETURN author_id, rawName, sharedPubs
ORDER BY sharedPubs DESC, rawName
