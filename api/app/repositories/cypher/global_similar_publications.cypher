// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Global vector similarity over all indexed publication nodes (no person/org scope).
// Optional DOI exclusion removes the anchor entity's own publications from hits.
CALL db.index.vector.queryNodes($indexName, $searchK, $prompt_embedding)
YIELD node AS pub, score
WHERE pub.name = 'DOI'
  AND NOT pub.value IN $excludeDois
RETURN pub.value    AS doi,
       pub.comment  AS title,
       pub.year     AS year,
       pub.category AS category,
       pub.abstract AS abstract,
       score
ORDER BY score DESC
LIMIT $limit
