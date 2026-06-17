import argparse
import logging
import sys
from datetime import date

import httpx
import app.repositories.driver as driver_module
from app.config import settings

log = logging.getLogger(__name__)

PURE_API_VERSION = "524"
PURE_PAGE_SIZE = 1000
_CURRENT_YEAR = date.today().year


def _current_departments(person: dict) -> list[str]:
    """Extract current org-unit names from a Pure person record."""
    departments: list[str] = []
    for assoc in person.get("staffOrganisationAssociations", []):
        period = assoc.get("period") or {}
        if not period:
            continue
        end_date = period.get("endDate")
        if end_date and int(end_date[:4]) < _CURRENT_YEAR:
            continue
        name_texts = assoc.get("organisationalUnit", {}).get("name", {}).get("text", [])
        if name_texts:
            name = name_texts[0].get("value", "").strip()
            if name and name not in departments:
                departments.append(name)
    return departments


def fetch_all_pure_departments(client: httpx.Client) -> dict[str, list[str]]:
    """Page through the Pure persons endpoint and return {pure_uuid: [dept, ...]} for all persons.

    Raises:
        httpx.HTTPError: On unrecoverable network or HTTP errors.
    """
    base_url = (
        f"{settings.PURE_URL.rstrip('/')}/ws/api/{PURE_API_VERSION}/persons"
        f"?fields=uuid,staffOrganisationAssociations.period.*"
        f",staffOrganisationAssociations.organisationalUnit.name.*"
        f"&size={PURE_PAGE_SIZE}"
    )
    headers = {"api-key": settings.PURE_API_KEY, "Accept": "application/json"}

    result: dict[str, list[str]] = {}
    offset = 0
    total = None

    while True:
        resp = client.get(f"{base_url}&offset={offset}", headers=headers, timeout=60.0)
        resp.raise_for_status()
        data = resp.json()

        if total is None:
            total = data["count"]
            pages = (total + PURE_PAGE_SIZE - 1) // PURE_PAGE_SIZE
            log.info("Pure has %d persons — fetching %d page(s) of %d.", total, pages, PURE_PAGE_SIZE)

        for person in data.get("items", []):
            uuid = person.get("uuid")
            if uuid:
                result[uuid] = _current_departments(person)

        offset += PURE_PAGE_SIZE
        fetched = min(offset, total)
        log.info("Fetched %d/%d persons from Pure.", fetched, total)

        if offset >= total:
            break

    return result


def find_persons_to_update(db, force: bool) -> list[tuple[str, str]]:
    """Return (pure_uuid, person_root_id) pairs that need updating."""
    condition = "" if force else " WHERE root.pure_departments IS NULL"
    query = (
        "MATCH (pure:RicgraphNode {name: 'PURE_ID_PERS'})-[:LINKS_TO]-(root:RicgraphNode {name: 'person-root'})"
        + condition
        + " RETURN DISTINCT pure.value AS pure_uuid, root.value AS person_root_id"
    )
    with db.session() as session:
        return [(r["pure_uuid"], r["person_root_id"]) for r in session.run(query)]


def store_departments_batch(db, batch: list[dict]) -> None:
    """Write a batch of {id, departments} rows to Neo4j in one transaction."""
    with db.session() as session:
        session.run(
            "UNWIND $rows AS row "
            "MATCH (root:RicgraphNode {name: 'person-root', value: row.id}) "
            "SET root.pure_departments = row.departments",
            rows=batch,
        )


def run(force: bool = False, write_batch_size: int = 500) -> None:
    if not settings.PURE_URL or not settings.PURE_API_KEY:
        log.error("PURE_URL and PURE_API_KEY must be set.")
        sys.exit(1)

    driver_module.connect_to_database()
    db = driver_module.get_driver()
    try:
        # Step 1: fetch all Pure persons in bulk (~29 API calls for 28k persons).
        with httpx.Client() as client:
            pure_map = fetch_all_pure_departments(client)
        log.info("Loaded %d persons from Pure.", len(pure_map))

        # Step 2: find Neo4j person-root nodes that need updating.
        persons = find_persons_to_update(db, force)
        total = len(persons)
        if total == 0:
            log.info("No persons to enrich. Done.")
            return
        log.info("Updating %d Neo4j person-root node(s).", total)

        # Step 3: bulk-write departments to Neo4j.
        with_depts = no_match = empty = 0
        batch: list[dict] = []

        for pure_uuid, person_root_id in persons:
            departments = pure_map.get(pure_uuid, [])
            batch.append({"id": person_root_id, "departments": departments})

            if departments:
                with_depts += 1
            elif pure_uuid in pure_map:
                empty += 1
            else:
                no_match += 1

            if len(batch) >= write_batch_size:
                store_departments_batch(db, batch)
                batch.clear()

        if batch:
            store_departments_batch(db, batch)

        log.info(
            "Done. With departments: %d, No current depts: %d, Not in Pure: %d, Total: %d",
            with_depts, empty, no_match, total,
        )
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    parser = argparse.ArgumentParser(description="Enrich Neo4j person-root nodes with current department data from Pure.")
    parser.add_argument("--force", action="store_true", help="Re-enrich all persons, even those already enriched.")
    parser.add_argument("--write-batch-size", type=int, default=500, help="Neo4j write batch size (default: 500).")
    args = parser.parse_args()
    run(force=args.force, write_batch_size=args.write_batch_size)


if __name__ == "__main__":
    main()
