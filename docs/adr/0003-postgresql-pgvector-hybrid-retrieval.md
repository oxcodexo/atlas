# ADR-0003: PostgreSQL with pgvector and full-text hybrid retrieval

- Status: Accepted
- Date: 2026-12-05

## Context

Course material mixes French prose with English technical terms, slides with
short labels, and exam questions with longer statements. Pure vector search
misses exact terms and acronyms; pure keyword search misses paraphrase. The
system also needs relational state (sources, review, quizzes, mastery, jobs) and
must run locally with minimal services.

## Decision

Use one PostgreSQL 17 database with the `pgvector` extension as both the
relational store and the retrieval engine:

- Full-text indexes in `french` and `english` configurations over page/chunk
  text.
- A vector column for embeddings, with the model and dimension pinned in
  configuration after the model doctor runs.
- Hybrid queries that run both retrievers and fuse results with reciprocal rank
  fusion (RRF).
- Ranking boosts for approved pages, official/external evidence, exam
  relevance, and recency. Drafts remain visible but rank lower.
- Sensitivity filtering before ranking: `personal` and `restricted` content is
  excluded from agent retrieval and is never embedded through 9Router.
- Embeddings cached by content hash, so unchanged chunks are not re-embedded.
- If embeddings fail, search degrades to full-text only and the response says
  so. There is no silent model fallback.

Exact SQL and HNSW parameters are implementation details. MCP tools and the
study API expose retrieval behavior; tests assert result properties and citation
validity, not query text.

## Consequences

- One service provides relational integrity, lexical search, and vector search.
- Retrieval quality can be tuned without adding another datastore.
- Embedding model changes require a re-embed job and a new index; the old index
  stays usable until the new one is complete.
- pgvector index parameters depend on the embedding dimension, so they are set
  after the doctor confirms the model.
- Very large corpora would eventually need partitioning or a dedicated search
  engine; that is out of scope for six courses on one host.

## Alternatives considered

- **Dedicated vector database (Qdrant, Weaviate):** rejected as another moving
  part and another backup target for a single-user corpus.
- **SQLite FTS + local vectors:** rejected; weaker concurrency, no `SKIP
  LOCKED`, and a second retrieval path to maintain.
- **Full-text only:** rejected; paraphrase and cross-language questions need
  semantic recall.
- **Vector only:** rejected; exact acronyms, formulas, and citation quotes need
  lexical matching.
