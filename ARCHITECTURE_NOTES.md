# Architecture Notes

## Table Handling During Ingestion

The current ingestion pipeline uses `DoclingLoader(..., export_type="doc_chunks")`, then applies a semantic chunker. There is no custom table-specific parser in this codebase, so tables are handled indirectly through Docling's document extraction. In practice, that means table content is likely converted into structured text chunks before embedding, rather than being stored as native row-column objects.

After extraction, the pipeline:

- merges very small chunks to avoid low-context fragments
- extracts page and heading metadata
- semantically re-chunks the content
- stores each chunk with `page`, `heading`, `source`, and `chunk_id`

That approach is good for retrieval, but it has a tradeoff: numeric tables may lose some strict tabular structure when converted into text. If higher table fidelity becomes important, the next step would be to add a dedicated table-normalization stage that preserves rows, columns, and headers explicitly in metadata or in a parallel structured store.

## Why This Embedding Model and Vector DB

The app uses OpenAI embeddings, currently defaulting to `text-embedding-3-large`, and stores vectors in Weaviate.

The rationale is:

- `text-embedding-3-large` is a strong general-purpose embedding model for semantic retrieval, especially when the documents are long, technical, and dense like SEC filings.
- It reduces the chance that financially related sections with different wording but similar meaning are missed during retrieval.
- Weaviate is a practical fit because it gives you vector storage, metadata filtering, retrieval integration, and straightforward local development in one system.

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
   Add metadata filters and document-level narrowing so the system does not search all chunks equally for every query.

5. Separate hot query traffic from ingestion traffic.
   Run the API, workers, and vector database as distinct scalable services.


The current design is a solid prototype, but 10,000 documents needs background ingestion, stronger indexing discipline, and production-style operational separation.
