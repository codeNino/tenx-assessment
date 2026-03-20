from dotenv import load_dotenv
import os


load_dotenv()


class SecretManager:

    _required_vars = ["OPENAI_KEY"]


    OPENAI_KEY : str = os.environ.get("OPENAI_KEY")
    OPENAI_EMBEDDING : str = os.environ.get("OPENAI_EMBEDDING", "text-embedding-3-large")
    OPENAI_LLM : str = os.environ.get("OPENAI_LLM", "gpt-5-nano")
    VECTOR_INDEX_NAME : str = os.environ.get("VECTOR_INDEX_NAME", "TenXVectorCollection")
    WEAVIATE_HOST: str = os.environ.get("WEAVIATE_HOST", "localhost")

    @staticmethod
    def validate_environment():

        missing_vars = [var for var in SecretManager._required_vars if var not in os.environ]

        if missing_vars:
            raise RuntimeError(
            f"Missing required environment variables: {', '.join(missing_vars)}"
            )

