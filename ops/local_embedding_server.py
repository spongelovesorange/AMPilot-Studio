#!/usr/bin/env python
"""Serve BGE-M3 query embeddings on loopback, so semantic search needs no API key.

The corpus vectors already exist on disk. Semantic search only needs the *query*
encoded by the same model -- one short string per search, not the 213,846 passages
again -- so a local CPU/MPS model is ample and there is nothing to pay per query.

semantic_corpus.embed_query accepts an `http://127.0.0.1` endpoint precisely for
this. It posts an OpenAI-shaped request and then refuses anything whose dimension,
unit length or reported model name does not match the imported corpus, so a wrong
model here fails loudly rather than returning a plausible ranking from an unrelated
vector space.

BGE-M3's dense vector is the CLS token of the last hidden state, L2-normalised, and
the model takes no query or passage prefix. That is what this reproduces.

    .venv-generator/bin/python ops/local_embedding_server.py            # 127.0.0.1:8770
    AMPILOT_EMBEDDING_BASE_URL=http://127.0.0.1:8770/v1                 # no key needed
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer

# Keep the weights with the project's other runtime caches, and set this before
# transformers is imported anywhere so the download and the load agree on a path.
os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent.parent / ".amp_runtime" / "model-cache" / "huggingface"))

MODEL_ID = os.getenv("AMPILOT_LOCAL_EMBEDDING_MODEL", "BAAI/bge-m3")
SERVED_AS = os.getenv("AMPILOT_LOCAL_EMBEDDING_NAME", "bge-m3")
HOST = "127.0.0.1"
PORT = int(os.getenv("AMPILOT_LOCAL_EMBEDDING_PORT", "8770"))
# The corpus chunks top out near 1,050 tokens, and queries are far shorter; this
# ceiling only guards against a pathological input.
MAX_TOKENS = int(os.getenv("AMPILOT_LOCAL_EMBEDDING_MAX_TOKENS", "2048"))

_lock = threading.Lock()
_model = None
_tokenizer = None
_device = "cpu"


def load():
    """Load once, on first request, so starting the server is instant."""
    global _model, _tokenizer, _device
    with _lock:
        if _model is not None:
            return
        import torch
        from transformers import AutoModel, AutoTokenizer
        started = time.monotonic()
        _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        model = AutoModel.from_pretrained(MODEL_ID)
        model.eval()
        # MPS is a large speedup on Apple silicon and falls back cleanly.
        _device = "mps" if torch.backends.mps.is_available() else "cpu"
        try:
            model.to(_device)
        except Exception:
            _device = "cpu"
            model.to(_device)
        _model = model
        print(f"loaded {MODEL_ID} on {_device} in {time.monotonic() - started:.1f}s", flush=True)


def embed(texts):
    import torch
    load()
    batch = _tokenizer(texts, padding=True, truncation=True, max_length=MAX_TOKENS, return_tensors="pt")
    batch = {key: value.to(_device) for key, value in batch.items()}
    with torch.no_grad():
        hidden = _model(**batch).last_hidden_state
    # BGE-M3 dense = CLS token, then L2 normalise. Do not mean-pool: that produces
    # a different, quietly wrong vector space from the one the corpus was built in.
    dense = torch.nn.functional.normalize(hidden[:, 0], p=2, dim=-1)
    return dense.float().cpu().tolist()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # Quiet by default; errors still surface.
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") in {"/health", "/v1/health"}:
            self._send(200, {"status": "ok", "model": SERVED_AS, "loaded": _model is not None, "device": _device})
        else:
            self._send(404, {"error": {"message": "Not found"}})

    def do_POST(self):
        if self.path.rstrip("/") not in {"/v1/embeddings", "/embeddings"}:
            self._send(404, {"error": {"message": "Not found"}})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            request = json.loads(self.rfile.read(length) or b"{}")
            texts = request.get("input")
            texts = [texts] if isinstance(texts, str) else list(texts or [])
            if not texts or not all(isinstance(text, str) for text in texts):
                raise ValueError("input must be a string or a list of strings")
            vectors = embed(texts)
        except Exception as exc:
            self._send(400, {"error": {"message": str(exc)[:300]}})
            return
        self._send(200, {
            "object": "list",
            # The caller checks this against the corpus manifest, so report the
            # name the corpus was built under, not the local checkpoint path.
            "model": SERVED_AS,
            "data": [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vectors)],
            "usage": {"prompt_tokens": 0, "total_tokens": 0},
        })


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        # HTTPServer.server_bind resolves the bound address with socket.getfqdn(),
        # a reverse DNS lookup that can stall for the resolver timeout on a machine
        # with no usable DNS -- before the socket ever starts listening. A loopback
        # service has no use for its FQDN, so bind and name it directly.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[0], self.server_address[1]


def main() -> int:
    server = Server((HOST, PORT), Handler)
    print(f"embedding endpoint: http://{HOST}:{PORT}/v1/embeddings  (model reported as {SERVED_AS})", flush=True)
    print(f"set AMPILOT_EMBEDDING_BASE_URL=http://{HOST}:{PORT}/v1   (no API key needed)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
