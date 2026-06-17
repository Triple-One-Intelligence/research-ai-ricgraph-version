// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

MATCH (pub:RicgraphNode {name: 'DOI', value: $doi})
RETURN pub.value AS doi, pub.comment AS title, pub.year AS year,
       pub.category AS category, pub.abstract AS abstract
LIMIT 1
