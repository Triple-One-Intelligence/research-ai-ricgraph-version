## `test_enrich.py`

Source: `api/tests/unit/scripts_tests/test_enrich.py`

### What it tests

The offline enrichment scripts under `api/scripts/`:

- **OpenAlex abstract reconstruction** (`scripts.openalex.reconstruct_abstract`):
  - rebuilds abstract text from an inverted index mapping words → positions
  - handles empty/`None` inputs
  - preserves ordering by numeric positions
- **OpenAlex fetching** (`scripts.openalex.fetch_abstract`):
  - returns reconstructed abstract when `abstract_inverted_index` is present
  - returns `None` on 404, missing inverted index, or HTTP errors
  - passes `mailto` param from `settings.OPENALEX_MAILTO`
- **Embedding generation** (`scripts.enrich.generate_embedding`):
  - supports new embed API shape: `{"embeddings": [[...]]}`
  - returns `None` on HTTP errors or missing response keys
- **Neo4j DOI selection** (`scripts.enrich.find_publication_dois`):
  - “normal” mode selects publications missing abstracts
  - “force” mode selects all publications
  - empty result yields empty DOI list
- **Writeback** (`scripts.enrich.store_enrichment`):
  - sends abstract + embedding to the expected Cypher statement params
- **Batch run orchestration** (`scripts.enrich.run` and CLI `main`)**:
  - exits early when AI service URL is missing
  - connects to DB and ensures vector index before processing
  - processes DOI batches, skipping when abstract/embedding is missing
  - closes driver on success and on exceptions
  - respects batch pause behavior
  - CLI arg parsing for `--force` and `--batch-size`

### How it is implemented

- Uses `MagicMock` HTTP clients with `.get()`/`.post()` returning controlled response objects.
- Uses `patch()` extensively to isolate:
  - settings
  - Neo4j driver module (`scripts.enrich.driver_module`)
  - time sleeps and downstream helper functions
- Emulates Neo4j session context manager behavior (`driver.session().__enter__/__exit__`) for query assertions.

### Value it adds

- **Maintains data pipeline correctness**: ensures enrichment scripts remain reliable and don’t corrupt graph data via wrong parameter mapping.
- **Prevents accidental API-shape drift**: embed endpoint response shape changes are caught here.
- **Improves operational safety**: validates early exits, resource cleanup, and skip behavior for missing upstream data.

### Coverage assessment

**Rating: Good across enrichment scripts (split test modules).**

| Script / module | Coverage |
|-----------------|----------|
| `scripts.enrich` (`run`, DOI fetch, store) | Good — [`test_enrich.py`](../unit/scripts_tests/test_enrich.py) |
| `scripts.openalex` (abstract fetch/reconstruct) | Good — in `test_enrich.py` |
| `scripts.enrich_departments.py` | Good — [`test_enrich_departments.py`](../unit/scripts_tests/test_enrich_departments.py) (3) |
| `scripts.enrich_affiliations.py` | Good — [`test_enrich_affiliations.py`](../unit/scripts_tests/test_enrich_affiliations.py) (3) |

### Production file coverage

Tests target `api/scripts/` enrichment jobs. Those modules are outside `--cov=app` and are not included in application line-coverage metrics.

### Test inventory

- `TestReconstructAbstract` (3), `TestFetchAbstract` (5), `TestGenerateEmbedding` (3)
- `TestFindPublicationDois` (3), `TestStoreEnrichment` (2) — includes null abstract
- `TestRun` (6)
- `TestMain` (2)

**Total: 24 tests** in `test_enrich.py`, plus **6** in department/affiliation helper modules (**30** script tests overall).

