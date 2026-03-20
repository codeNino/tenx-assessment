import re
from hashlib import sha1
from typing import List, Tuple, Optional
from langchain_docling import DoclingLoader
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from docling_core.transforms.chunker import HierarchicalChunker

from .chunker import SemanticChunker, sanitize_text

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
            doc.page_content = sanitize_text(doc.page_content)
            if not buffer:
                buffer = doc
                continue

            if len(buffer.page_content) < min_chars:
                buffer.page_content = sanitize_text(buffer.page_content + "\n" + doc.page_content)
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

    def _extract_fiscal_years(self, text: str, heading: Optional[str]) -> List[str]:
        combined = f"{heading or ''} {text}"
        years = re.findall(r"(?:FY)?(20\d{2})", combined, flags=re.IGNORECASE)
        return sorted(set(years))

    def _extract_financial_terms(self, text: str, heading: Optional[str]) -> List[str]:
        financial_terms = [
            "net sales",
            "revenue",
            "research and development",
            "r&d",
            "gross margin",
            "operating income",
            "net income",
            "services",
            "iphone",
            "mac",
            "ipad",
            "greater china",
            "americas",
            "risk factors",
            "reconciliation",
        ]
        combined = f"{heading or ''} {text}".lower()
        return [term for term in financial_terms if term in combined]

    def _contains_table_like_content(self, text: str, heading: Optional[str]) -> bool:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        digit_count = sum(char.isdigit() for char in text)
        digit_density = digit_count / max(len(text), 1)
        heading_text = (heading or "").lower()

        return (
            len(lines) >= 3
            and digit_density > 0.08
            and (
                any(keyword in heading_text for keyword in ("table", "statement", "reconciliation", "net sales"))
                or any("  " in line for line in lines)
                or any("\t" in line for line in lines)
            )
        )

    def _infer_section_type(
        self,
        text: str,
        heading: Optional[str],
        contains_table: bool,
    ) -> str:
        combined = f"{heading or ''} {text}".lower()

        if contains_table:
            return "table"
        if "risk factor" in combined or "competitive" in combined:
            return "risk"
        if "note " in combined or "reconciliation" in combined:
            return "note"
        if any(term in combined for term in ("consolidated statement", "net sales", "balance sheet", "cash flow")):
            return "financial_statement"
        if "management" in combined and "discussion" in combined:
            return "md&a"
        return "narrative"

    def _format_chunk_text(self, text: str, metadata: dict) -> str:
        labels = [
            f"Source: {metadata.get('source')}",
            f"Page: {metadata.get('page')}",
            f"Heading: {metadata.get('heading') or 'Unknown'}",
            f"Section Type: {metadata.get('section_type')}",
            f"Contains Table: {metadata.get('contains_table')}",
            f"Chunk Sequence: {metadata.get('chunk_sequence')}",
        ]
        return sanitize_text("\n".join(labels) + "\n\n" + text.strip())

    def _build_safe_metadata(
        self,
        *,
        file_source: str,
        page: Optional[int],
        heading: Optional[str],
        contains_table: bool,
        section_type: str,
        fiscal_years: List[str],
        financial_terms: List[str],
        start_index: Optional[int] = None,
        end_index: Optional[int] = None,
        chunk_sequence: Optional[int] = None,
        chunk_id: Optional[str] = None,
    ) -> dict:
        metadata = {
            "page": page,
            "heading": sanitize_text(heading or "Unknown"),
            "source": file_source,
            "contains_table": contains_table,
            "section_type": section_type,
            "fiscal_years": fiscal_years,
            "financial_terms": financial_terms,
        }

        if start_index is not None:
            metadata["start_index"] = start_index
        if end_index is not None:
            metadata["end_index"] = end_index
        if chunk_sequence is not None:
            metadata["chunk_sequence"] = chunk_sequence
        if chunk_id is not None:
            metadata["chunk_id"] = chunk_id

        return metadata

    def _split_table_document(self, doc: Document) -> List[Document]:
        doc.page_content = sanitize_text(doc.page_content)
        lines = [line.strip() for line in doc.page_content.splitlines() if line.strip()]
        if len(lines) <= 6:
            doc.metadata["start_index"] = 0
            doc.metadata["end_index"] = len(doc.page_content)
            return [doc]

        header_lines = lines[:2]
        data_lines = lines[2:]
        chunks: List[Document] = []
        search_from = 0

        for start in range(0, len(data_lines), 4):
            rows = data_lines[start : start + 4]
            chunk_text = sanitize_text("\n".join(header_lines + rows))
            found_at = doc.page_content.find(chunk_text, search_from)
            if found_at == -1:
                found_at = doc.page_content.find(chunk_text)
            if found_at == -1:
                found_at = search_from
            end_index = found_at + len(chunk_text)
            metadata = {
                **dict(doc.metadata),
                "start_index": found_at,
                "end_index": end_index,
            }
            chunks.append(Document(page_content=chunk_text, metadata=metadata))
            search_from = end_index

        return chunks or [doc]

    def extract_and_semantic_chunk(self, file_source: str) -> List[Document]:
        # We only need Docling's structural extraction here. Our own chunking happens
        # below, so we avoid HybridChunker and its tokenizer-bound 512 token limit.
        loader = DoclingLoader(
            file_source,
            export_type="doc_chunks",
            chunker=HierarchicalChunker(),
        )
        docs = loader.load()

        docs = self._merge_small_chunks(docs)

        final_docs = []

        for doc in docs:
            doc.page_content = sanitize_text(doc.page_content)
            page, heading = self._extract_page_and_heading(doc.metadata)
            contains_table = self._contains_table_like_content(doc.page_content, heading)
            section_type = self._infer_section_type(doc.page_content, heading, contains_table)
            fiscal_years = self._extract_fiscal_years(doc.page_content, heading)
            financial_terms = self._extract_financial_terms(doc.page_content, heading)

            base_metadata = self._build_safe_metadata(
                file_source=file_source,
                page=page,
                heading=heading,
                contains_table=contains_table,
                section_type=section_type,
                fiscal_years=fiscal_years,
                financial_terms=financial_terms,
            )
            doc.metadata = base_metadata

            if contains_table:
                chunks = self._split_table_document(doc)
            else:
                chunks = self._semantic_chunker.create_documents(
                    [doc.page_content],
                    metadatas=[doc.metadata],
                )

            for i, chunk in enumerate(chunks):
                start_index = chunk.metadata.get("start_index", 0)
                end_index = chunk.metadata.get("end_index", start_index + len(chunk.page_content))
                content_hash = sha1(chunk.page_content.encode("utf-8")).hexdigest()[:12]
                identifier = (
                    f"{file_source}_{page}_{heading}_{start_index}_{end_index}_{content_hash}"
                )
                chunk_id = generate_uuid5(identifier, namespace=SecretManager.VECTOR_INDEX_NAME)

                chunk.metadata = self._build_safe_metadata(
                    file_source=file_source,
                    page=page,
                    heading=heading,
                    contains_table=contains_table,
                    section_type=section_type,
                    fiscal_years=fiscal_years,
                    financial_terms=financial_terms,
                    start_index=start_index,
                    end_index=end_index,
                    chunk_sequence=i,
                    chunk_id=chunk_id,
                )
                
                chunk.id = chunk_id
                chunk.page_content = self._format_chunk_text(chunk.page_content, chunk.metadata)

            final_docs.extend(chunks)

        return final_docs
