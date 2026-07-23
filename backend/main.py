"""
main.py
-------
FastAPI server for the RAG app. Loads the pre-built FAISS index and the
generation model ONCE at startup, then serves questions over HTTP.

Run manually for testing:
    source venv/bin/activate
    uvicorn main:app --host 0.0.0.0 --port 8000

In production this is run by the systemd service (see deploy/ragapp.service).
"""

import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import HuggingFaceEmbeddings
from transformers import pipeline

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("rag-app")

# ---------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------
INDEX_FOLDER = os.environ.get("RAG_INDEX_FOLDER", "./faiss_index")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
GENERATOR_MODEL = os.environ.get("RAG_GEN_MODEL", "Qwen/Qwen2.5-7B-Instruct")
TOP_K = int(os.environ.get("RAG_TOP_K", "5"))
MAX_NEW_TOKENS = int(os.environ.get("RAG_MAX_NEW_TOKENS", "800"))
# ---------------------------------------------------------------------

state = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ---- startup ----
    index_path = Path(INDEX_FOLDER)
    if not index_path.exists():
        raise RuntimeError(
            f"No FAISS index found at '{INDEX_FOLDER}'. "
            f"Run ingest.py first to build it."
        )

    logger.info("Loading embedding model...")
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)

    logger.info("Loading FAISS index...")
    state["vectorstore"] = FAISS.load_local(
        INDEX_FOLDER,
        embeddings,
        allow_dangerous_deserialization=True,
    )

    logger.info("Loading generation model (%s)...", GENERATOR_MODEL)
    state["generator"] = pipeline(
        "text-generation",
        model=GENERATOR_MODEL,
        device_map="auto",
    )

    logger.info("Startup complete. Ready to serve.")
    yield
    # ---- shutdown ----
    state.clear()


app = FastAPI(title="RAG Research Assistant", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    answer: str
    sources: list[str]


def build_prompt(question: str, context: str) -> str:
    return f"""
You are a document question answering assistant.

Rules:

1. Use ONLY the provided context.
2. Do NOT use outside knowledge.
3. Do NOT guess.
4. If the answer is not explicitly present in the context,
   reply exactly:

I cannot find the answer in the provided documents.

Context:
{context}

Question:
{question}

Answer:
"""


@app.post("/api/ask", response_model=AskResponse)
def ask(payload: AskRequest):
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    vectorstore = state["vectorstore"]
    generator = state["generator"]

    docs = vectorstore.similarity_search(question, k=TOP_K)

    if not docs:
        return AskResponse(
            answer="I cannot find the answer in the provided documents.",
            sources=[],
        )

    context = "\n\n".join(
        f"Source: {d.metadata['source']}\n{d.page_content[:2000]}" for d in docs
    )

    prompt = build_prompt(question, context)

    output = generator(
        prompt,
        max_new_tokens=MAX_NEW_TOKENS,
        do_sample=False,
        temperature=0.0,
    )

    answer = output[0]["generated_text"]
    if "Answer:" in answer:
        answer = answer.split("Answer:")[-1].strip()

    sources = sorted(set(d.metadata["source"] for d in docs))

    return AskResponse(answer=answer, sources=sources)


@app.get("/api/health")
def health():
    return {"status": "ok", "ready": "vectorstore" in state and "generator" in state}


# ---- serve the frontend ----
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/")
def root():
    return FileResponse(static_dir / "index.html")
