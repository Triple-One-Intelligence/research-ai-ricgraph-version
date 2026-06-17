// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Maps scored publication DOIs to organisation members who authored those publications.
// Each row in $rows must provide `doi` and `score` (from vector similarity on org-scoped pubs).
UNWIND $rows AS row
MATCH (org:RicgraphNode {value: $entityId})
      -[:LINKS_TO]-(member:RicgraphNode {name: 'person-root'})
      -[:LINKS_TO]-(pub:RicgraphNode {name: 'DOI', value: row.doi})
WHERE NOT coalesce(pub.category, '') IN $excludeCategories
RETURN member.value AS author_id,
       row.doi AS doi,
       toFloat(row.score) AS score,
       pub.comment AS title
