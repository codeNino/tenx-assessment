import asyncio

from .rag.database import VectorDBHandler
from .rag.ingestion import IngestionHandler
from langchain_core.language_models import BaseLanguageModel

from typing import Any, AsyncIterator, List
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage

from langchain_classic.retrievers.contextual_compression import (
    ContextualCompressionRetriever,
)

from loguru import logger
from langchain_classic.retrievers.document_compressors import LLMListwiseRerank

from .workflow.agent import get_tenx_agent, AgentResponse, ToolContext

class TenXService:

    def __init__(self, llm: BaseLanguageModel, db: VectorDBHandler, ingestor: IngestionHandler):
        self._db = db
        self._ingestor = ingestor
        self._agent = get_tenx_agent(llm)
        self._retriever = ContextualCompressionRetriever(
                base_compressor=LLMListwiseRerank.from_llm(llm), 
                base_retriever=db.get_hybrid_retriever()
            )
        self._history : List[BaseMessage] = []

    def _build_tool_context(self) -> ToolContext:
        return ToolContext(retriever=self._retriever)

    def _build_messages(self, query: str) -> List[BaseMessage]:
        return self._history + [HumanMessage(query)]

    def _progress_message_for_event(self, event: dict[str, Any]) -> str | None:
        event_type = event.get("event")
        name = event.get("name")

        if event_type == "on_chat_model_start":
            return "Thinking through your question"

        if event_type == "on_tool_start":
            if name == "search_knowledge_base":
                return "Searching the knowledge base"
            if name == "Python_REPL":
                return "Checking calculations"
            return "Using a tool"

        if event_type == "on_tool_end":
            if name == "search_knowledge_base":
                return "Reviewing the retrieved evidence"
            if name == "Python_REPL":
                return "Folding calculations into the answer"
            return "Processing tool results"

        if event_type == "on_chat_model_end":
            return "Drafting the final response"

        return None

    def _coerce_agent_response(self, payload: Any) -> AgentResponse | None:
        if isinstance(payload, AgentResponse):
            return payload

        if isinstance(payload, dict):
            if "structured_response" in payload:
                return self._coerce_agent_response(payload["structured_response"])

            if "message" in payload:
                return AgentResponse.model_validate(payload)

        return None

    def _stream_chunks(self, text: str, chunk_size: int = 24) -> List[str]:
        if not text:
            return []

        words = text.split()
        if not words:
            return [text]

        chunks: List[str] = []
        current = ""

        for word in words:
            candidate = f"{current} {word}".strip()
            if current and len(candidate) > chunk_size:
                chunks.append(f"{current} ")
                current = word
                continue
            current = candidate

        if current:
            chunks.append(current)

        return chunks


    def ingest_from_uri(self, uri: str, force_overwrite: bool = False):
        try:
            if self._db.source_exists(uri):
                if not force_overwrite:
                    logger.info(f"Skipping ingestion because source already exists: {uri}")
                    return

                logger.info(f"Source already exists. Replacing stored chunks for: {uri}")
                self._db.delete_by_source(uri)

            chunks = self._ingestor.extract_and_semantic_chunk(uri)
            doc_ids = [doc.metadata.get("chunk_id") for doc in chunks]
            store = self._db.get_store()
            store.add_documents(chunks, ids=doc_ids)
            logger.success(f"Successfully ingested document : {uri}")
        except Exception as e:
            logger.error(str(e))


    def ask_agent(self, query: str) -> AgentResponse:
        messages = self._build_messages(query)
        agent_response: AgentResponse = self._agent.invoke({"messages": messages}, 
        context=self._build_tool_context()).get("structured_response")
        self._history.extend([HumanMessage(query), AIMessage(agent_response.message)])
        return agent_response

    def retrieve_contexts(self, query: str) -> List[str]:
        docs = self._retriever.invoke(query)
        return [doc.page_content for doc in docs]

    async def stream_agent(self, query: str) -> AsyncIterator[dict[str, Any]]:
        messages = self._build_messages(query)
        structured_response: AgentResponse | None = None
        last_progress = None

        yield {"type": "progress", "content": "Understanding your question"}

        async for event in self._agent.astream_events(
            {"messages": messages},
            context=self._build_tool_context(),
            version="v2",
        ):
            progress_message = self._progress_message_for_event(event)
            if progress_message and progress_message != last_progress:
                last_progress = progress_message
                yield {"type": "progress", "content": progress_message}

            if event.get("event") != "on_chain_end":
                continue

            structured_response = self._coerce_agent_response(
                event.get("data", {}).get("output")
            )
            if structured_response is not None:
                break

        if structured_response is None:
            raise RuntimeError("Agent did not return a structured response.")

        self._history.extend([HumanMessage(query), AIMessage(structured_response.message)])

        for chunk in self._stream_chunks(structured_response.message):
            yield {"type": "token", "content": chunk}
            await asyncio.sleep(0)

        yield {
            "type": "final",
            "response": structured_response.model_dump(),
        }

        
    
