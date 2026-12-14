"""Tiny fake OpenAI-compatible server. Standard library only. Runs inside the test container; no network.

POST /v1/embeddings       -> deterministic "sign vector" derived from a hash of the input text
POST /v1/chat/completions -> for Mem0's "extract facts" request returns one fixed fact per new message;
                             the fact carries the canary text when the message carries it.
Everything else about the model is fake on purpose: this test is about bytes on disk, not answer quality.
"""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canary as C  # noqa: E402


def embed(text: str):
    return C.sign_vector("emb:" + text, C.DIM)


def fact_for(content: str) -> str:
    """Deterministic 'derived fact' for one user message."""
    if C.DEL in content:
        return f"The user's access code is {C.DEL}."
    if C.KEEP in content:
        return f"The user's access code is {C.KEEP}."
    return "Fact: " + content.strip()[:200]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silence
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path.endswith("/embeddings"):
            inp = body.get("input", "")
            inp = [inp] if isinstance(inp, str) else inp
            return self._send({"object": "list", "model": body.get("model", "stub-embed"),
                               "data": [{"object": "embedding", "index": i, "embedding": embed(t)} for i, t in enumerate(inp)],
                               "usage": {"prompt_tokens": 1, "total_tokens": 1}})
        if self.path.endswith("/chat/completions"):
            user = next((m["content"] for m in reversed(body.get("messages", [])) if m.get("role") == "user"), "")
            m = re.search(r"## New Messages\n(.*?)\n\n## Observation Date", user, re.S)
            memories = []
            if m:
                for line in m.group(1).split("\n"):
                    line = re.sub(r"^(user|assistant|system)\s*:\s*", "", line.strip())
                    if line:
                        memories.append({"text": fact_for(line), "attributed_to": "user"})
            content = json.dumps({"memory": memories})
            return self._send({"id": "stub", "object": "chat.completion", "created": 0, "model": body.get("model", "stub-llm"),
                               "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        self.send_response(404); self.end_headers()


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 18080), H).serve_forever()
