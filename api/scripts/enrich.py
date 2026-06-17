# This program has been developed by students from the bachelor Computer Science at Utrecht
# University within the Software Project course.
# © Copyright Utrecht University (Department of Information and Computing Sciences)

import argparse
import logging
import sys
import time

import httpx
import app.repositories.driver as driver_module
from app.config import settings
from scripts.openalex import fetch_abstract

log = logging.getLogger(__name__)


def generate_embedding(text: str, client: httpx.Client) -> list[float] | None:
    """Return an embedding vector for the given text via Ollama, or None on failure.

    Args:
        text: Text to embed.
        client: Shared httpx client for connection reuse.

    Returns:
        Embedding vector as a list of floats, or ``None`` if the request fails.
    """
    try:
        resp = client.post(
            f"{settings.AI_SERVICE_URL}/api/embed",
            json={
                "model": settings.EMBED_MODEL,
                "input": text,
                "options": {"num_gpu": settings.EMBED_NUM_GPU},
            },
            timeout=60.0,
        )
        resp.raise_for_status()
        embeddings = resp.json().get("embeddings")
        if embeddings and embeddings[0]:
            return embeddings[0]
        return None
    except httpx.HTTPError:
        log.exception("Embedding error")
        return None


def find_publication_dois(db, force: bool) -> list[str]:
    """Return DOIs for publication nodes that still need enrichment.

    Args:
        db: Active Neo4j driver instance.
        force: When ``True``, returns all DOIs regardless of existing abstracts.

    Returns:
        List of DOI strings for publications to enrich.
    """
    base = "MATCH (n:RicgraphNode) WHERE n.name = 'DOI' AND n.value IS NOT NULL"
    condition = "" if force else " AND n.abstract IS NULL"
    query = f"{base}{condition} RETURN n.value AS doi"
    with db.session() as session:
        return [r["doi"] for r in session.run(query)]


def store_enrichment(db, doi: str, abstract: str, embedding: list[float]):
    """Write the abstract and embedding vector back to the publication node in Neo4j.

    Args:
        db: Active Neo4j driver instance.
        doi: DOI of the publication node to update.
        abstract: Abstract text to store.
        embedding: Embedding vector to store.
    """
    with db.session() as session:
        session.run(
            "MATCH (n:RicgraphNode {name: 'DOI', value: $doi}) "
            "SET n.abstract = $abstract, n.embedding = $embedding",
            doi=doi,
            abstract=abstract,
            embedding=embedding,
        )


def run(force: bool = False, batch_size: int = 50):
    """Enrich all eligible publication nodes with abstracts and embeddings.

    Connects to Neo4j, queries for DOIs needing enrichment, fetches abstracts
    from OpenAlex, generates embeddings via Ollama, and writes results back.

    Args:
        force: When ``True``, re-enriches all publications even those with existing abstracts.
        batch_size: Number of items to process before logging a progress checkpoint.
    """
    if not settings.AI_SERVICE_URL:
        log.error("AI_SERVICE_URL env var must be set.")
        sys.exit(1)

    driver_module.connect_to_database()
    db = driver_module.get_driver()
    try:
        driver_module.ensure_vector_index(db, settings.EMBED_DIMENSIONS)

        dois = find_publication_dois(db, force)
        total = len(dois)
        if total == 0:
            log.info("No publications to enrich. Done.")
            return

        log.info("Found %d publication(s) to enrich.", total)
        enriched = 0
        skipped = 0

        with httpx.Client() as client:
            for i, doi in enumerate(dois, 1):
                log.info("[%d/%d] %s", i, total, doi)

                abstract = fetch_abstract(doi, client)
                if not abstract:
                    log.info("No abstract found, skipping.")
                    skipped += 1
                    continue

                embedding = generate_embedding(abstract, client)
                if not embedding:
                    log.warning("Embedding failed, skipping.")
                    skipped += 1
                    continue

                store_enrichment(db, doi, abstract, embedding)
                enriched += 1
                log.info("OK (%d chars, %d-dim vector)", len(abstract), len(embedding))

                # Be polite to OpenAlex (they ask for <10 req/s)
                time.sleep(0.15)
                if i % batch_size == 0:
                    log.info("Processed %d/%d, pausing briefly...", i, total)
                    time.sleep(1)

        log.info("Done. Enriched: %d, Skipped: %d, Total: %d", enriched, skipped, total)
    finally:
        db.close()


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(
        description="Enrich Neo4j publication nodes with abstracts and embeddings."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-enrich all publications, even those that already have abstracts.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Pause briefly every N items (default: 50).",
    )
    args = parser.parse_args()
    run(force=args.force, batch_size=args.batch_size)


if __name__ == "__main__":
    main()
