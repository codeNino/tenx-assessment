from pydantic import BaseModel, Field
from dataclasses import dataclass
from typing import Optional

from langchain_core.vectorstores.base import VectorStoreRetriever


@dataclass
class ToolContext:
    retriever: VectorStoreRetriever



class AgentResponse(BaseModel):
    message: str = Field(
        description="Your response to the user's prompt or query"
    )
    citation_chunk: Optional[str] = Field(
        description="The most relevant context you found from knowledge base to answer or respond adequately to user.\
            Only provide if you searched the knowledge base and found relevant context",
            default=None
    )
    citation_source_page: Optional[int] = Field(
        description="Page Number associated with most relevant context found from knowledge base critical to answer"
    )
