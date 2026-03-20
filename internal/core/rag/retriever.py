import re
from collections import defaultdict
from typing import Iterable, List, Sequence

from langchain_core.documents import Document


class FinancialRetriever:
    def __init__(
        self,
        focused_retriever,
        exploratory_retriever,
        top_k: int = 8,
    ):
        self._focused_retriever = focused_retriever
        self._exploratory_retriever = exploratory_retriever
        self._top_k = top_k

    def _normalize_terms(self, query: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[a-zA-Z0-9&%-]+", query.lower())
            if len(token) > 2
        }

    def _extract_years(self, query: str) -> set[str]:
        return set(re.findall(r"(?:fy)?20\d{2}", query.lower()))

    def _is_numeric_question(self, query: str) -> bool:
        numeric_markers = (
            "calculate",
            "difference",
            "percentage",
            "growth",
            "rate",
            "change",
            "split",
            "variance",
            "how much",
            "what percent",
        )
        lowered = query.lower()
        return any(marker in lowered for marker in numeric_markers)

    def _build_subqueries(self, query: str) -> List[str]:
        subqueries = [query]
        lowered = query.lower()

        if self._is_numeric_question(query):
            subqueries.extend(
                [
                    f"exact table values for {query}",
                    f"financial statement note reconciliation for {query}",
                    f"page with exact figures for {query}",
                ]
            )

        if "risk" in lowered:
            subqueries.append(f"risk factors for {query}")

        years = self._extract_years(query)
        for year in years:
            subqueries.append(f"{query} {year} exact figures")

        return list(dict.fromkeys(subqueries))

    def _metadata_terms(self, doc: Document) -> str:
        fields = [
            str(doc.metadata.get("heading", "")),
            str(doc.metadata.get("section_type", "")),
            " ".join(doc.metadata.get("financial_terms", [])),
            " ".join(doc.metadata.get("fiscal_years", [])),
        ]
        return " ".join(fields).lower()

    def _score_document(self, doc: Document, query: str) -> float:
        query_terms = self._normalize_terms(query)
        content = doc.page_content.lower()
        metadata_text = self._metadata_terms(doc)
        doc_terms = self._normalize_terms(f"{content} {metadata_text}")

        overlap = len(query_terms & doc_terms)
        score = float(overlap)

        if doc.metadata.get("contains_table") and self._is_numeric_question(query):
            score += 4.0

        if doc.metadata.get("section_type") in {"financial_statement", "note", "table"}:
            score += 2.0

        query_years = self._extract_years(query)
        doc_years = {year.lower() for year in doc.metadata.get("fiscal_years", [])}
        if query_years and query_years & doc_years:
            score += 3.0

        if any(token in metadata_text for token in ("reconciliation", "segment", "net sales")):
            score += 1.5

        return score

    def _dedupe_documents(self, docs: Iterable[Document]) -> Sequence[Document]:
        unique = {}
        for doc in docs:
            key = doc.metadata.get("chunk_id") or (
                doc.metadata.get("page"),
                doc.metadata.get("heading"),
                doc.page_content,
            )
            unique[key] = doc
        return list(unique.values())

    def invoke(self, query: str) -> List[Document]:
        gathered_docs = []

        for subquery in self._build_subqueries(query):
            gathered_docs.extend(self._focused_retriever.invoke(subquery))
            gathered_docs.extend(self._exploratory_retriever.invoke(subquery))

        unique_docs = self._dedupe_documents(gathered_docs)
        scored_docs = defaultdict(list)

        for doc in unique_docs:
            score = self._score_document(doc, query)
            scored_docs[score].append(doc)

        ranked_scores = sorted(scored_docs.keys(), reverse=True)
        ranked_docs: List[Document] = []
        for score in ranked_scores:
            ranked_docs.extend(scored_docs[score])

        return ranked_docs[: self._top_k]
