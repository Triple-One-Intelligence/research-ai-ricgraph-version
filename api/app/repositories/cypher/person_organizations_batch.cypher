// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

// Lists organisation nodes linked from each person-root (affiliations).
UNWIND $authorIds AS aid
MATCH (root:RicgraphNode {value: aid, name: 'person-root'})
      -[:LINKS_TO]-(organization:RicgraphNode {category: 'organization'})
RETURN DISTINCT aid AS author_id,
       organization.value AS organization_id,
       organization.value AS name
