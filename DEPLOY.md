# Deploying the RAG Research Assistant on Hostinger

## 0. What you're deploying

- **Backend**: FastAPI (`main.py`) that loads a pre-built FAISS index and the
  Qwen2.5-1.5B-Instruct generator once at startup, then answers questions over HTTP.
- **Ingestion**: a separate one-time script (`ingest.py`) that reads your docs
  folder and builds the FAISS index — kept separate from serving so you're not
  rebuilding embeddings on every restart.
- **Frontend**: a single static `index.html` served by FastAPI itself — no
  separate frontend server needed.
- **Process manager**: systemd, so the app survives reboots and crashes.
- **Reverse proxy**: nginx + Let's Encrypt, so you get a domain + HTTPS instead
  of exposing port 8000 directly.

## 1. Choose your VPS plan and OS

Qwen2.5-1.5B plus embeddings plus FAISS is comfortable on **4 vCPU / 8GB RAM**
(Hostinger's KVM 4 plan or similar). Going lower will work but generation will
be noticeably slower.

In the screen you're on (`Choose what to install`), pick **Ubuntu** under
**Plain OS** — use the latest LTS offered (22.04 or 24.04). Avoid a control
panel image for this; you'll be doing everything from the command line.

## 2. First login and basic hardening

```bash
ssh root@YOUR_SERVER_IP

apt update && apt upgrade -y

# create a non-root user to run the app
adduser raguser
usermod -aG sudo raguser

# basic firewall
ufw allow OpenSSH
ufw allow 80
ufw allow 443
ufw enable
```

From here on, do the app-specific steps as `raguser` where possible (switch
with `su - raguser`), reserving `sudo` for system-level steps.

## 3. Install system dependencies

```bash
sudo apt install -y python3.12-venv python3-pip nginx git build-essential
```

## 4. Get the project onto the server

From your local machine (where these files are), upload the project folder:

```bash
scp -r rag_app raguser@YOUR_SERVER_IP:/tmp/ragapp_upload
```

Then on the server:

```bash
sudo mkdir -p /opt/ragapp
sudo mv /tmp/ragapp_upload/* /opt/ragapp/
sudo chown -R raguser:raguser /opt/ragapp
```

Also upload your **documents folder** (the equivalent of your old
`drive/MyDrive/Docs`) to `/opt/ragapp/backend/docs`:

```bash
scp -r /path/to/local/Docs raguser@YOUR_SERVER_IP:/opt/ragapp/backend/docs
```

## 5. Set up the Python environment

```bash
cd /opt/ragapp/backend
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

This will take a while the first time (torch + transformers are large downloads).

## 6. Build the FAISS index

```bash
cd /opt/ragapp/backend
source venv/bin/activate
RAG_DOCS_FOLDER=./docs RAG_INDEX_FOLDER=./faiss_index python ingest.py
```

You should see `Index saved to: ./faiss_index` at the end. Re-run this any
time your source documents change — the running server won't pick up new
documents until it's restarted after a fresh `ingest.py` run.

## 7. Test the server manually

```bash
cd /opt/ragapp/backend
source venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000
```

From another terminal (or your browser, using `http://YOUR_SERVER_IP:8000`),
confirm you get the UI and that `/api/health` returns `{"status":"ok",...}`.
The first question will be slow (model loading is lazy for the pipeline's
first forward pass on some setups) — this is expected. Ctrl+C to stop once
confirmed working.

## 8. Run it permanently with systemd

```bash
sudo cp /opt/ragapp/deploy/ragapp.service /etc/systemd/system/ragapp.service
sudo systemctl daemon-reload
sudo systemctl enable ragapp
sudo systemctl start ragapp
sudo systemctl status ragapp
```

Check logs any time with:

```bash
sudo journalctl -u ragapp -f
```

## 9. Put nginx in front of it, with a domain

Point your domain's DNS A record at `YOUR_SERVER_IP` first (in Hostinger's
DNS panel, or wherever the domain is managed).

```bash
sudo cp /opt/ragapp/deploy/ragapp.nginx.conf /etc/nginx/sites-available/ragapp
sudo nano /etc/nginx/sites-available/ragapp   # replace research.yourdomain.com
sudo ln -s /etc/nginx/sites-available/ragapp /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

Visit `http://research.yourdomain.com` — you should now see the UI through nginx.

## 10. Add HTTPS

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d research.yourdomain.com
```

Certbot edits the nginx config to redirect HTTP → HTTPS and sets up
auto-renewal. Test renewal with `sudo certbot renew --dry-run`.

## 11. Updating documents later

```bash
# upload new/changed files into /opt/ragapp/backend/docs, then:
cd /opt/ragapp/backend
source venv/bin/activate
python ingest.py
sudo systemctl restart ragapp
```

---

## Optional but recommended: swap in llama.cpp for faster CPU generation

The Hugging Face `pipeline` for Qwen2.5-1.5B on CPU is noticeably slower than
a quantized GGUF model run through `llama.cpp` / `llama-cpp-python`. Given
you've already looked at Ollama/llama.cpp for offline RAG pipelines, this is
a worthwhile follow-up:

1. Download a GGUF quant of Qwen2.5-1.5B-Instruct (Q4_K_M is a good
   speed/quality tradeoff) from Hugging Face.
2. `pip install llama-cpp-python`
3. Replace the `transformers.pipeline` call in `main.py` with a
   `Llama(model_path=..., n_ctx=4096)` instance and swap the `generator(...)`
   call for `llm.create_completion(...)`.

This alone can cut response time by 3-5x on CPU-only hardware. I can write
that version of `main.py` out fully if you want to go that route — just say
the word once the base deployment is working.

## Troubleshooting

- **`systemctl status ragapp` shows failed / restarting loop** — check
  `journalctl -u ragapp -n 50` for the actual Python traceback. Most common
  cause: `faiss_index` folder missing (re-run `ingest.py`) or wrong Python
  path in the service file.
- **Out-of-memory kills** — check `dmesg | grep -i kill`. If the OOM killer is
  hitting the process, upgrade RAM or switch to the llama.cpp quantized model
  above, which uses far less memory.
- **Slow first response** — normal; the model warms up on first inference.
  Subsequent requests are faster.
- **502 from nginx** — the FastAPI process isn't running or isn't listening on
  127.0.0.1:8000. Check `sudo systemctl status ragapp`.
