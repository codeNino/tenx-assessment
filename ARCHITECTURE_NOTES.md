# Architecture Notes

## Table Handling During Ingestion

The ingestion pipeline now uses Docling primarily for structural extraction, then applies custom chunking logic in the app. We avoid relying on Docling's default hybrid tokenizer chunker and instead:

- sanitize extracted text before embeddings
- detect table-like sections using heading cues, line shape, and numeric density
- split table-heavy content differently from narrative content
- preserve stable `start_index` and `end_index` offsets
- attach metadata such as `section_type`, `contains_table`, `fiscal_years`, and `financial_terms`

This is still not a true relational table parser, but it is much better suited to financial statements and reconciliation tables than the earlier generic chunking approach. The remaining future improvement would be explicit row-column preservation for calculations that depend on exact table structure.

## Why This Embedding Model and Vector DB

The app uses OpenAI embeddings, currently defaulting to `text-embedding-3-large`, and stores vectors in Weaviate.

The rationale is:

- `text-embedding-3-large` is a strong general-purpose embedding model for semantic retrieval, especially when the documents are long, technical, and dense like SEC filings.
- It reduces the chance that financially related sections with different wording but similar meaning are missed during retrieval.
- Weaviate is a practical fit because it gives you vector storage, metadata filtering, retrieval integration, and straightforward local development in one system.
- The updated design gets more value from Weaviate because retrieval now uses metadata such as source, section type, years, and finance terms instead of treating every chunk as plain text only.

For this project, that combination is a sensible tradeoff between retrieval quality, implementation speed, and operational simplicity.

## How I Would Scale This to 10,000 Documents

To scale this design, I would change both ingestion and retrieval architecture.

1. Move ingestion out of FastAPI startup and into an asynchronous job system.
   Use a queue plus worker processes so ingestion is decoupled from API availability.

2. Store document-level metadata separately.
   Track source URI, ingestion status, version, checksum, and timestamps so reingestion and overwrite decisions are reliable.

3. Partition and batch aggressively.
   Batch embedding calls, parallelize document parsing, and tune chunk sizes per document type.

4. Improve retrieval strategy.
   Extend the current finance-aware retriever into a production retrieval tier with metadata filters, query planners, and stronger reranking.

5. Separate hot query traffic from ingestion traffic.
   Run the API, workers, and vector database as distinct scalable services.

6. Add evaluation and regression gates.
   Use the existing Ragas evaluation harness in CI so retrieval and ingestion changes are measured against benchmark questions before deployment.

The current design is now a much stronger prototype than the original baseline, but 10,000 documents still needs background ingestion, stronger indexing discipline, and production-style operational separation.
