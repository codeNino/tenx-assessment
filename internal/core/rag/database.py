from langchain_weaviate import WeaviateVectorStore

from langchain_core.embeddings import Embeddings
import weaviate
from weaviate.collections.classes.config import DataType, Property
from weaviate.classes.query import Filter

from internal.config.secret import SecretManager

class VectorDBHandler:

    _METADATA_PROPERTIES = {
        "source": DataType.TEXT,
        "heading": DataType.TEXT,
        "page": DataType.INT,
        "chunk_id": DataType.TEXT,
        "contains_table": DataType.BOOL,
        "section_type": DataType.TEXT,
        "fiscal_years": DataType.TEXT_ARRAY,
        "financial_terms": DataType.TEXT_ARRAY,
    }

    def __init__(self, client: weaviate.WeaviateClient, embedding: Embeddings):
        self._client = client
        self._store = WeaviateVectorStore(
            client=client,
            index_name=SecretManager.VECTOR_INDEX_NAME,
            text_key="text",
            embedding=embedding
            )
        self._ensure_metadata_schema()

    def _ensure_metadata_schema(self):
        collection = self._client.collections.get(SecretManager.VECTOR_INDEX_NAME)
        config = collection.config.get(simple=True)

        existing_properties = set()
        for prop in getattr(config, "properties", []) or []:
            name = getattr(prop, "name", None)
            if name:
                existing_properties.add(name)

        for property_name, data_type in self._METADATA_PROPERTIES.items():
            if property_name in existing_properties:
                continue

            collection.config.add_property(
                Property(
                    name=property_name,
                    data_type=data_type,
                    index_filterable=True,
                    index_searchable=data_type in {DataType.TEXT, DataType.TEXT_ARRAY},
                )
            )
        

    def get_store(self):
        return self._store
    
    def get_similarity_retriever(self, k: int = 8):
        return self._store.as_retriever(
            search_type="similarity",
            search_kwargs={
                "alpha": 0.5,
                "k": k
            }
        )

    def get_mmr_retriever(self, k: int = 12, fetch_k: int = 24):
        return self._store.as_retriever(
            search_type="mmr",
            search_kwargs={
                "k": k,
                "fetch_k": fetch_k,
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
