from typing import List, Tuple, Optional
from langchain_docling import DoclingLoader
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from .chunker import SemanticChunker

from weaviate.util import generate_uuid5
from internal.config.secret import SecretManager

class IngestionHandler:

    def __init__(self, embeddings: Embeddings):
        self._semantic_chunker = SemanticChunker(
            embeddings,
            breakpoint_threshold_type="percentile",
            breakpoint_threshold_amount=95,
        )

    def _merge_small_chunks(self, docs: List[Document], min_chars: int = 300):
        merged = []
        buffer = None

        for doc in docs:
            if not buffer:
                buffer = doc
                continue

            if len(buffer.page_content) < min_chars:
                buffer.page_content += "\n" + doc.page_content
            else:
                merged.append(buffer)
                buffer = doc

        if buffer:
            merged.append(buffer)

        return merged

    def _extract_page_and_heading(
        self, metadata: dict
    ) -> Tuple[Optional[int], Optional[str]]:
        dl_meta = metadata.get("dl_meta", {})

        pages = set()
        heading = None

        for item in dl_meta.get("doc_items", []):
            for prov in item.get("prov", []):
                if "page_no" in prov:
                    pages.add(prov["page_no"])

        page = min(pages) if pages else None

        headings = dl_meta.get("headings", [])
        if headings:
            heading = headings[0]

        return page, heading

    def extract_and_semantic_chunk(self, file_source: str) -> List[Document]:
        loader = DoclingLoader(file_source, export_type="doc_chunks")
        docs = loader.load()

        docs = self._merge_small_chunks(docs)

        final_docs = []

        for doc in docs:
            page, heading = self._extract_page_and_heading(doc.metadata)

            chunks = self._semantic_chunker.split_documents([doc])

            for i, chunk in enumerate(chunks):
                identifier = f"{file_source}_{page}_{heading}_{i}"
                chunk_id = generate_uuid5(identifier, namespace=SecretManager.VECTOR_INDEX_NAME)

                chunk.metadata = {
                    "page": page,
                    "heading": heading,
                    "source": file_source,
                    "chunk_id": chunk_id,
                }
                
                chunk.id = chunk_id

            final_docs.extend(chunks)

        return final_docs