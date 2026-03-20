from langchain_weaviate import WeaviateVectorStore

from langchain_core.embeddings import Embeddings
import weaviate
from weaviate.classes.query import Filter

from internal.config.secret import SecretManager

class VectorDBHandler:

    def __init__(self, client: weaviate.WeaviateClient, embedding: Embeddings):
        self._client = client
        self._store = WeaviateVectorStore(
            client=client,
            index_name=SecretManager.VECTOR_INDEX_NAME,
            text_key="text",
            embedding=embedding
            )
        

    def get_store(self):
        return self._store
    
    def get_hybrid_retriever(self):
        return self._store.as_retriever(
            search_type="similarity",
            search_kwargs={
                "alpha": 0.5,
                "k": 5
            }
        )

    def source_exists(self, source: str) -> bool:
        collection = self._client.collections.get(SecretManager.VECTOR_INDEX_NAME)
        response = collection.query.fetch_objects(
            filters=Filter.by_property("source").equal(source),
            limit=1,
        )
        return bool(response.objects)

    def delete_by_source(self, source: str):
        collection = self._client.collections.get(SecretManager.VECTOR_INDEX_NAME)
        return collection.data.delete_many(
            where=Filter.by_property("source").equal(source)
        )

    def delete_all(self):
        collection = self._client.collections.get(SecretManager.VECTOR_INDEX_NAME)
        collection.data.delete_many(
            where=Filter.by_id().not_equal("00000000-0000-0000-0000-000000000000")
        )
