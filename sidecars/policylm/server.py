"""Standalone PolicyLM scoring sidecar.

PolicyLM (musubilabs/policylm-1.7b) pins transformers>=4.57,<5, which conflicts
with Pigeon's transformers 5 (Shieldstral). So PolicyLM runs here, in its own
release venv, and Pigeon proxies policy-scoring requests to it over HTTP.

Run with the PolicyLM release's own interpreter, not Pigeon's:

    ~/ROOST/vibecheck/policylm-1.7b/.venv/bin/python server.py <release_dir> [port]

API (what Pigeon's policylm provider calls):

    POST /score   {"policy": "<policy text>", "content": "<text to judge>"}
               -> {"score": <float 0..1>}
    GET  /health  -> "ok"

The score is PolicyLM's custom-policy ("explicit" mode) unsafe_score for the
policy carried as a single category string. Inference is serialized: one local
model instance is the bottleneck, so a lock queues concurrent callers.
"""

import json
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RELEASE = Path(sys.argv[1]).absolute() if len(sys.argv) > 1 else Path(__file__).resolve().parent
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8901
# Policy text + content; far above any legitimate request, far below OOM territory.
_MAX_BODY_BYTES = 1_000_000

sys.path.insert(0, str(RELEASE / "inference"))
from policylm_infer import PolicyLM  # noqa: E402

_model = PolicyLM.load(RELEASE)
_task = _model.config["explicit_schema_task_name"]
_lock = threading.Lock()
print(f"policylm sidecar: loaded {RELEASE.name} on {_model.device}, task={_task}", flush=True)


def _score(policy: str, content: str) -> float:
    with _lock:
        result = _model.score_policy([content], task_name=_task, categories=[policy])[0]
    return float(result["unsafe_score"])


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._json(200, {"status": "ok"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/score":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            self._json(400, {"error": "invalid content-length"})
            return
        if length < 0:
            self._json(400, {"error": "invalid content-length"})
            return
        if length > _MAX_BODY_BYTES:
            self._json(413, {"error": "request body too large"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json(400, {"error": "invalid JSON"})
            return
        try:
            score = _score(body.get("policy") or "", body.get("content") or "")
        except Exception:
            # Log the real error server-side; never leak details to the caller.
            traceback.print_exc(file=sys.stderr)
            self._json(500, {"error": "internal error"})
            return
        self._json(200, {"score": score})

    def log_message(self, *args) -> None:  # quiet; Pigeon logs its own calls
        pass


if __name__ == "__main__":
    print(f"policylm sidecar: listening on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
