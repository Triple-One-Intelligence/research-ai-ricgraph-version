"""Enrich non-UU person-root nodes with their primary affiliation from OpenAlex.

Run once after `enrich_departments.py` has been run so that `pure_departments` is
populated for all UU persons. This script only processes persons who:
  - have an OPENALEX_ID_PERS node linked in the graph, AND
  - have `pure_departments IS NULL` (i.e. are not UU staff).

The `last_known_institutions[0].display_name` field from the OpenAlex /authors
endpoint is written to `external_organization` on the person-root node.

An empty string is written for persons where OpenAlex returns no institution, so
that re-runs (without --force) do not re-query those persons unnecessarily.
"""

import argparse
import logging
import time

import httpx
import app.repositories.driver as driver_module

log = logging.getLogger(__name__)

_OPENALEX_AUTHORS_URL = "https://api.openalex.org/authors"
_BATCH_SIZE = 100
_MAILTO = settings.OPENALEX_MAILTO
_REQUEST_DELAY = 0.11  # stay within the polite-pool ~10 req/s limit


def _short_id(raw_id: str) -> str:
    """Return the bare OpenAlex ID (e.g. 'A1234') regardless of whether the full URL was stored."""
    return raw_id.rsplit("/", 1)[-1] if "/" in raw_id else raw_id


def _fetch_batch(client: httpx.Client, openalex_ids: list[str]) -> dict[str, str]:
    """Return {short_id: institution_display_name} for each author that has one."""
    filter_str = "|".join(_short_id(oid) for oid in openalex_ids)
    resp = client.get(
        _OPENALEX_AUTHORS_URL,
        params={
            "filter": f"ids.openalex:{filter_str}",
            "select": "id,last_known_institutions",
            "per-page": str(_BATCH_SIZE),
            "mailto": _MAILTO,
        },
        timeout=60.0,
    )
    resp.raise_for_status()

    result: dict[str, str] = {}
    for author in resp.json().get("results", []):
        short = _short_id(author.get("id", ""))
        institutions = author.get("last_known_institutions") or []
        if institutions:
            name = institutions[0].get("display_name", "").strip()
            if name:
                result[short] = name
    return result


def _find_persons(db, force: bool) -> list[tuple[str, str]]:
    """Return (openalex_id, person_root_id) for non-UU persons that need enriching."""
    condition = "" if force else " AND root.external_organization IS NULL"
    query = (
        "MATCH (oa:RicgraphNode {name: 'OPENALEX_ID_PERS'})-[:LINKS_TO]-(root:RicgraphNode {name: 'person-root'})"
        " WHERE (root.pure_departments IS NULL OR size(coalesce(root.pure_departments, [])) = 0)"
        + condition
        + " RETURN DISTINCT oa.value AS openalex_id, root.value AS person_root_id"
    )
    with db.session() as session:
        return [(r["openalex_id"], r["person_root_id"]) for r in session.run(query)]


def _store_batch(db, batch: list[dict]) -> None:
    with db.session() as session:
        session.run(
            "UNWIND $rows AS row "
            "MATCH (root:RicgraphNode {name: 'person-root', value: row.id}) "
            "SET root.external_organization = row.organization",
            rows=batch,
        )


def run(force: bool = False, write_batch_size: int = 500) -> None:
    driver_module.connect_to_database()
    db = driver_module.get_driver()
    try:
        persons = _find_persons(db, force)
        total = len(persons)
        if total == 0:
            log.info("No persons to enrich. Done.")
            return
        log.info("Found %d non-UU person(s) with OpenAlex IDs to enrich.", total)

        id_map = {oa_id: root_id for oa_id, root_id in persons}
        all_ids = list(id_map.keys())

        found = not_found = 0
        write_batch: list[dict] = []

        with httpx.Client() as client:
            for i in range(0, len(all_ids), _BATCH_SIZE):
                chunk = all_ids[i : i + _BATCH_SIZE]
                affiliations = _fetch_batch(client, chunk)

                for raw_id in chunk:
                    org = affiliations.get(_short_id(raw_id), "")
                    write_batch.append({"id": id_map[raw_id], "organization": org})
                    if org:
                        found += 1
                    else:
                        not_found += 1

                if len(write_batch) >= write_batch_size:
                    _store_batch(db, write_batch)
                    write_batch.clear()

                log.info("Processed %d/%d.", min(i + _BATCH_SIZE, total), total)
                time.sleep(_REQUEST_DELAY)

        if write_batch:
            _store_batch(db, write_batch)

        log.info(
            "Done. With affiliation: %d, No affiliation found: %d, Total: %d",
            found, not_found, total,
        )
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    parser = argparse.ArgumentParser(description="Enrich non-UU person-root nodes with OpenAlex affiliation data.")
    parser.add_argument("--force", action="store_true", help="Re-enrich all persons, even those already enriched.")
    parser.add_argument("--write-batch-size", type=int, default=500)
    args = parser.parse_args()
    run(force=args.force, write_batch_size=args.write_batch_size)


if __name__ == "__main__":
    main()
