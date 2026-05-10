from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import connect, init_db
from app.ingestion import ingest_file, ingest_source_folder
from app.llm import answer_question, answer_question_stream
from app.retrieval import build_index, search
from app.text_extractors import SUPPORTED_EXTENSIONS


settings = get_settings()
init_db()

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_dir = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=12)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)


class FeedbackRequest(BaseModel):
    question: str
    answer: str
    rating: int = Field(..., ge=-1, le=1)
    comment: str | None = None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/stats")
def stats() -> dict[str, int | bool | str]:
    with connect() as conn:
        documents = conn.execute("SELECT COUNT(*) AS count FROM documents").fetchone()["count"]
        chunks = conn.execute("SELECT COUNT(*) AS count FROM chunks").fetchone()["count"]
    return {
        "documents": documents,
        "chunks": chunks,
        "llm_configured": bool(settings.llm_api_key),
        "llm_model": settings.llm_model if settings.llm_api_key else "",
        "embedding_model": settings.embedding_model,
        "embedding_dim": 1024,
    }


@app.get("/api/documents")
def list_documents() -> list[dict[str, object]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, stored_path, status, chunks_count, error, created_at
            FROM documents
            ORDER BY created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/documents/upload")
async def upload_documents(files: list[UploadFile] = File(...)) -> dict[str, object]:
    results = []
    for upload in files:
        suffix = Path(upload.filename or "").suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            results.append({"filename": upload.filename, "error": f"不支持的文件类型：{suffix}", "skipped": True})
            continue
        target = _unique_upload_path(upload.filename or f"upload{suffix}")
        with target.open("wb") as file:
            file.write(await upload.read())
        result = ingest_file(target, copy_to_uploads=False, rebuild=False)
        results.append(result.__dict__)
    indexed = build_index()
    return {"results": results, "indexed_chunks": indexed}


@app.post("/api/ingest/source-folder")
def ingest_folder() -> dict[str, object]:
    results = ingest_source_folder(rebuild=True)
    return {"results": [result.__dict__ for result in results]}


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int) -> dict[str, object]:
    with connect() as conn:
        row = conn.execute("SELECT id FROM documents WHERE id = ?", (document_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="资料不存在")
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
        conn.commit()
    indexed = build_index()
    return {"deleted": document_id, "indexed_chunks": indexed}


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, object]:
    results = search(request.question, top_k=request.top_k, min_score=request.min_score)
    answer, used_llm = await answer_question(request.question, results)
    return {
        "answer": answer,
        "used_llm": used_llm,
        "sources": [
            {
                "chunk_id": result.chunk_id,
                "document_id": result.document_id,
                "source": result.source,
                "page": result.page,
                "section": result.section,
                "score": result.score,
                "text": result.text,
            }
            for result in results
        ],
    }


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest):
    results = search(request.question, top_k=request.top_k, min_score=request.min_score)
    sources_data = [
        {
            "chunk_id": r.chunk_id,
            "document_id": r.document_id,
            "source": r.source,
            "page": r.page,
            "section": r.section,
            "score": r.score,
            "text": r.text,
        }
        for r in results
    ]

    async def generate():
        import json
        # First send sources as a JSON event
        yield f"data: {json.dumps({'type': 'sources', 'data': sources_data}, ensure_ascii=False)}\n\n"
        # Then stream answer tokens
        async for token in answer_question_stream(request.question, results):
            yield f"data: {json.dumps({'type': 'token', 'data': token}, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.post("/api/feedback")
def feedback(request: FeedbackRequest) -> dict[str, str]:
    with connect() as conn:
        conn.execute(
            "INSERT INTO feedback (question, answer, rating, comment) VALUES (?, ?, ?, ?)",
            (request.question, request.answer, request.rating, request.comment),
        )
        conn.commit()
    return {"status": "ok"}


def _unique_upload_path(filename: str) -> Path:
    safe_name = Path(filename).name
    target = settings.upload_dir / safe_name
    if not target.exists():
        return target
    counter = 1
    while True:
        candidate = settings.upload_dir / f"{target.stem}_{counter}{target.suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
