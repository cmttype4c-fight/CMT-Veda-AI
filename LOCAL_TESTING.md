# Testing the RAG App Locally (before Hostinger)

24GB RAM is more than enough for this stack (FAISS + all-MiniLM + Qwen2.5-1.5B
all fit comfortably in a few GB). No GPU is required — it'll run on CPU.

Commands below are given for **Windows PowerShell** first, with the
Linux/Mac equivalent noted where it differs.

## 1. Check Python is installed

```powershell
python --version
```

You need **3.10, 3.11, or 3.12**. If it's missing or older, install from
python.org (check "Add python.exe to PATH" during install).

## 2. Get the project onto your PC

Unzip/copy the `rag_app` folder you downloaded to somewhere convenient, e.g.
`C:\Users\<you>\rag_app`. It should look like:

```
rag_app/
  backend/
    main.py
    ingest.py
    requirements.txt
    static/index.html
  deploy/
  DEPLOY.md
```

## 3. Create and activate a virtual environment

```powershell
cd C:\Users\<you>\rag_app\backend
python -m venv venv
venv\Scripts\Activate.ps1
```

> If PowerShell blocks the activation script with an execution-policy error,
> run this once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

Linux/Mac equivalent:
```bash
cd rag_app/backend
python3 -m venv venv
source venv/bin/activate
```

Your prompt should now show `(venv)` at the start of the line.

## 4. Install dependencies

```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

This downloads torch, transformers, etc. — a few GB, so it'll take some
minutes depending on your internet connection. This is a one-time cost.

## 5. Add your documents

Create a `docs` folder inside `backend` and drop your PDFs/DOCX/TXT/MD/CSV
files in there:

```powershell
mkdir docs
# copy your files into rag_app\backend\docs
```

## 6. Build the FAISS index

```powershell
$env:RAG_DOCS_FOLDER="./docs"
$env:RAG_INDEX_FOLDER="./faiss_index"
python ingest.py
```

Linux/Mac equivalent:
```bash
RAG_DOCS_FOLDER=./docs RAG_INDEX_FOLDER=./faiss_index python ingest.py
```

First run will also download the `all-MiniLM-L6-v2` embedding model
(~90MB) from Hugging Face — needs internet access. You should see:

```
Loaded N documents
Created N chunks
Building FAISS index...
Index saved to: ./faiss_index
```

## 7. Start the server

```powershell
$env:RAG_INDEX_FOLDER="./faiss_index"
uvicorn main:app --host 127.0.0.1 --port 8000
```

Linux/Mac:
```bash
RAG_INDEX_FOLDER=./faiss_index uvicorn main:app --host 127.0.0.1 --port 8000
```

First launch also downloads Qwen2.5-1.5B-Instruct (~3GB) — again, one-time,
needs internet. Wait for:

```
Loading generation model (Qwen/Qwen2.5-1.5B-Instruct)...
Startup complete. Ready to serve.
```

## 8. Open the UI

Go to **http://127.0.0.1:8000** in your browser. You should see the chat
interface. Ask something you know is in one of your documents.

Expect each answer to take anywhere from a few seconds to ~30-60 seconds
depending on your CPU — this is normal for a 1.5B model running on CPU
without quantization. This local test is about confirming correctness, not
final speed; the llama.cpp swap mentioned in `DEPLOY.md` is what you'd use
to speed this up later, on the server or locally.

## 9. Sanity-check the API directly (optional)

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/ask -H "Content-Type: application/json" -d "{\"question\": \"your test question here\"}"
```

Or just check it's alive:
```powershell
curl.exe http://127.0.0.1:8000/api/health
```

## 10. Stop the server

`Ctrl+C` in the terminal running uvicorn.

## Iterating on your documents

Every time you add/change files in `backend/docs`, re-run step 6
(`python ingest.py`), then restart the server (step 7) — it only loads the
index at startup, it doesn't watch the folder live.

## Troubleshooting

- **`pip install` fails on torch** — on Windows, torch's CPU wheel installs
  automatically via PyPI for standard setups; if it fails, install it
  explicitly first: `pip install torch --index-url https://download.pytorch.org/whl/cpu`
  then re-run `pip install -r requirements.txt`.
- **`ModuleNotFoundError`** — you likely forgot to activate the venv in the
  current terminal session (step 3) before running pip/python commands.
- **First request hangs for a long time** — expected on CPU with the plain
  HF pipeline; let it finish once so you know the pipeline works end-to-end.
- **`No FAISS index found`** — you skipped or the path doesn't match between
  step 6 and step 7; make sure `RAG_INDEX_FOLDER` is set the same way both
  times, or just always run both commands from the same terminal session.
- **Port 8000 already in use** — add `--port 8001` (or any free port) to the
  uvicorn command in step 7.

Once this all works locally, moving to Hostinger is just repeating the same
`ingest.py` → `uvicorn`/systemd steps on the server, as described in
`DEPLOY.md`.
