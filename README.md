# 10X Agentic RAG Pipeline

This project is a FastAPI microservice with a lightweight chat UI for querying SEC filing content through a LangChain-based RAG pipeline backed by Weaviate. On startup, the app triggers document ingestion for a configured source URI and then serves both JSON and streaming query flows.

## Architecture

The app is organized around a few clear layers:

- `main.py`: FastAPI entrypoint. It validates request bodies with `AgentRequest`, mounts the static UI, exposes REST and streaming endpoints, and closes the Weaviate connection on shutdown.
- `internal/core/factory.py`: Composition root. This file wires together the shared infrastructure for the app, including the Weaviate client, OpenAI embeddings model, OpenAI chat model, vector database handler, ingestion handler, and `TenXService`.
- `internal/core/service.py`: Application service. `TenXService` is the main orchestration layer. It handles two core operations:
  - `ingest_from_uri(...)` downloads and chunks a document, then stores the resulting vectors in Weaviate.
    - Before ingesting, it checks whether the source URI already exists in the vector store.
    - It accepts a `force_overwrite` flag to delete and rebuild the existing source entries when you explicitly want to refresh them.
  - `ask_agent(...)` sends the user question through the agent workflow and returns a structured response.
  - `stream_agent(...)` emits curated progress events while the agent works, then streams the final answer text and returns the final structured payload.
- `internal/core/rag/ingestion.py`: Ingestion pipeline. This layer loads the source document with Docling, merges undersized chunks, semantically chunks the content, and attaches metadata such as page, heading, source, and `chunk_id`.
- `internal/core/rag/database.py`: Vector database adapter. This wraps `WeaviateVectorStore` and exposes the store plus a retriever used by the agent.
- `internal/core/workflow/agent.py`: Agent definition. This creates the LangChain agent, registers tools, applies a tool call limit, and configures structured output.
- `internal/config/secret.py`: Environment configuration. This loads values from `.env` and validates required settings such as `OPENAI_KEY`.
- `static/`: Minimal frontend served directly by FastAPI. It provides a chat-like interface that posts to the streaming endpoint and renders both progress updates and the final answer.

## Endpoints

- `GET /`: Serves the static chat UI.
- `GET /health`: Simple health check endpoint.
- `POST /query`: Returns the final structured agent response as JSON.
- `POST /query/stream`: Returns a server-sent event stream for chat-style rendering.

## Request Flow

When the app starts:

1. FastAPI runs the lifespan hook.
2. The service triggers ingestion for the configured SEC filing URI in the background.
3. The ingestion layer checks whether that source URI already exists in Weaviate.
4. If it already exists, ingestion is skipped unless `force_overwrite=True` is used.
5. If it does not exist, the document is loaded, chunked, embedded, and stored in the vector database.

When a client calls `POST /query`:

1. FastAPI validates the JSON body with `AgentRequest`.
2. The app passes `request.question` into `TenXService`.
3. `TenXService` invokes the LangChain agent.
4. The agent uses the retriever backed by Weaviate to search the ingested document.
5. The final answer is returned as structured JSON.

When the UI calls `POST /query/stream`:

1. FastAPI validates the request body with `AgentRequest`.
2. `TenXService.stream_agent(...)` listens to LangChain/LangGraph events.
3. The backend emits curated progress updates such as searching, reviewing evidence, and drafting the answer.
4. After the agent finishes, the backend streams the final answer text in chunks.
5. The final structured response is sent with citation metadata for the UI.

## Main Components

- API framework: FastAPI
- LLM and embeddings: OpenAI via LangChain
- Document loading and chunking: Docling plus semantic chunking
- Vector database: Weaviate
- Frontend: Static HTML, CSS, and JavaScript mounted by FastAPI
- Container orchestration: Docker Compose via the `Makefile`

## Running The App

The project is designed to run through Docker Compose, and the `Makefile` gives you simple commands for that.

### 1. Set environment variables

Create or update `.env` with at least:

```env
OPENAI_KEY=your_openai_api_key
```

Optional settings supported by the app include:

- `OPENAI_EMBEDDING`
- `OPENAI_LLM`
- `VECTOR_INDEX_NAME`
- `WEAVIATE_HOST`

If you run with Docker Compose, you will usually want `WEAVIATE_HOST=tenx-weaviate-db` so the API container can reach the Weaviate container over the Compose network.

### 2. Start the stack

Run:

```bash
make run-microservice
```

This target runs:

```bash
docker compose up -d --build
```

It starts:

- `api`: the FastAPI microservice on port `8000`
- `database`: the Weaviate instance on port `8080`

After startup:

```text
UI: http://localhost:8000
Health check: http://localhost:8000/health
Weaviate: http://localhost:8080
```

### 3. Stop and clean the stack

Run:

```bash
make clean-microservice
```

This removes the containers, volumes, and locally built images for the stack.

## Using The App

Open `http://localhost:8000` in your browser to use the mounted chat UI.

The UI:

- sends your question to `POST /query/stream`
- shows progress updates while the agent is working
- renders the final answer in a chat-style assistant bubble
- displays citation details when available

## API Examples

### JSON response

```bash
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question":"What were the key highlights from the filing?"}'
```

### Streaming response

```bash
curl -N -X POST http://localhost:8000/query/stream \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"question":"What were the key highlights from the filing?"}'
```

## Notes

- The static frontend is bundled into the Docker image with the backend code.
- The current streaming behavior exposes curated progress states, not raw chain-of-thought and not raw tool output.
- The current `TenXService` keeps in-memory chat history, so responses may reflect prior queries made during the same app process.
- Startup ingestion is enabled in the FastAPI lifespan hook.
- Repeated startups do not reingest the same source URI unless you call `ingest_from_uri(..., force_overwrite=True)`.
- `.env` currently stores secrets, so it should not be committed with real API keys.
