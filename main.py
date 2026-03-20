from internal.config.secret import SecretManager

from internal.core.factory import weaviate_client, service

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel


from loguru import logger

import asyncio
import json
from pathlib import Path

SecretManager.validate_environment()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


class AgentRequest(BaseModel):
    question: str

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Trigger File ingestion")
    asyncio.create_task(asyncio.to_thread(
        service.ingest_from_uri,
        "https://s2.q4cdn.com/470004039/files/doc_financials/2025/ar/_10-K-2025-As-Filed.pdf",
    ))
    yield
    logger.info("Close connection to weaviate instance")
    weaviate_client.close()
    
app = FastAPI(title="10X Agentic RAG Pipeline",
    lifespan=lifespan)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def homepage():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health_check():
    return JSONResponse({"healthy" : True})

@app.post("/query")
async def prompt_agent(request: AgentRequest):
    try:
        return JSONResponse(service.ask_agent(request.question).model_dump())
    except Exception as e:
        logger.error(str(e))
        return JSONResponse("Service Unavailable", 500)

@app.post("/query/stream")
async def stream_agent(request: AgentRequest):
    async def event_stream():
        try:
            async for event in service.stream_agent(request.question):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(str(e))
            yield f"event: error\ndata: {json.dumps({'message': 'Service Unavailable'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        log_level="debug",
        reload=True,
        timeout_graceful_shutdown=30
    )
    
