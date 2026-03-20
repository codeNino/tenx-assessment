from langchain_openai import OpenAIEmbeddings, ChatOpenAI
import weaviate

from internal.config.secret import SecretManager

from internal.core.rag.database import VectorDBHandler
from internal.core.rag.ingestion import IngestionHandler

from internal.core.service import TenXService

weaviate_client = weaviate.connect_to_local(host=SecretManager.WEAVIATE_HOST)

embeddings = OpenAIEmbeddings(model=SecretManager.OPENAI_EMBEDDING, 
            api_key=SecretManager.OPENAI_KEY)

llm = ChatOpenAI(model=SecretManager.OPENAI_LLM, api_key=SecretManager.OPENAI_KEY)

vector_db = VectorDBHandler(weaviate_client, embeddings)

ingestion_handler = IngestionHandler(embeddings)

service = TenXService(llm, vector_db, ingestion_handler)

# vector_db.delete_all()


def get_service_dependency():
    return service
