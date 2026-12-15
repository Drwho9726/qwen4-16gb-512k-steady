"""End-to-end mock-backend tests for cache_proxy.py (zero GPU / zero network)."""
from __future__ import annotations

import http.server
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import cache_proxy as cp

LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class _MockLlamaBackend:
    """Minimal HTTP mock implementing llama-server /health, /v1/models, /slots, /v1/chat/completions."""

    def __init__(self, kv_dir: Path, delay_s: float = 0.0):
        self.kv_dir = kv_dir
        self.delay_s = delay_s
        self.chat_calls = 0
        self.restore_calls = 0
        self.save_calls = 0
        self.lock = threading.Lock()
        backend = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                return

            def _reply_json(self, code: int, obj: dict) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/health":
                    self._reply_json(200, {"status": "ok"})
                elif self.path == "/v1/models":
                    self._reply_json(200, {"data": [{"id": "Qwen4-35B-A3B-Uncensored", "meta": {"n_ctx": 204800}}]})
                else:
                    self._reply_json(404, {"error": "not found"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length > 0 else b"{}"
                req = json.loads(body.decode("utf-8"))

                if self.path.startswith("/slots/") and "action=save" in self.path:
                    fname = req["filename"]
                    (backend.kv_dir / fname).write_bytes(b"KVSTATE" * 32)
                    with backend.lock:
                        backend.save_calls += 1
                    self._reply_json(200, {"n_saved": 256, "n_written": 224})
                    return

                if self.path.startswith("/slots/") and "action=restore" in self.path:
                    fname = req["filename"]
                    exists = (backend.kv_dir / fname).exists()
                    with backend.lock:
                        backend.restore_calls += 1
                    self._reply_json(200, {"n_restored": 256 if exists else 0})
                    return

                if self.path == "/v1/chat/completions":
                    if backend.delay_s > 0:
                        time.sleep(backend.delay_s)
                    with backend.lock:
                        backend.chat_calls += 1
                        call_idx = backend.chat_calls
                    reply = {
                        "id": f"mock-{call_idx}",
                        "object": "chat.completion",
                        "created": int(time.time()),
                        "model": req.get("model", "Qwen4-35B-A3B-Uncensored"),
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": f"mock-answer-{call_idx}"},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 120, "completion_tokens": 12, "total_tokens": 132},
                        "timings": {"prompt_n": 120, "predicted_n": 12, "cache_n": 0},
                    }
                    self._reply_json(200, reply)
                    return

                self._reply_json(404, {"error": "unknown endpoint"})

        class _Server(http.server.ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = _Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _http_json(url: str, payload: dict | None = None) -> tuple[int, dict, dict]:
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    with LOCAL_OPENER.open(req, timeout=10) as resp:
        return resp.status, dict(resp.headers.items()), json.loads(resp.read().decode("utf-8"))


def test_e2e_endpoints_response_cache_and_tool_order_invariance(work_dir: Path) -> None:
    kv_dir = work_dir / "kv_slots"
    kv_dir.mkdir(parents=True, exist_ok=True)
    backend = _MockLlamaBackend(kv_dir)
    proxy = cp.start_proxy_server(
        listen_host="127.0.0.1",
        listen_port=0,
        backend_host="127.0.0.1",
        backend_port=backend.port,
        cache_dir=work_dir,
        n_slots=2,
        runtime_meta={"listen_port": 8090, "n_ctx": 204800, "n_parallel": 2, "has_vision": True, "has_video": False},
    )
    proxy_port = proxy.server_address[1]
    t = threading.Thread(target=proxy.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{proxy_port}"
    try:
        code, _, cfg = _http_json(f"{base}/agent/config")
        assert code == 200
        assert cfg["model_id"] == "Qwen4-35B-A3B-Uncensored"
        assert cfg["capabilities"]["tools"] is True

        code, _, models = _http_json(f"{base}/v1/models")
        assert code == 200
        assert models["data"][0]["context_length"] == 204800

        tools_ab = [
            {"type": "function", "function": {"name": "a_tool", "parameters": {}}},
            {"type": "function", "function": {"name": "b_tool", "parameters": {}}},
        ]
        tools_ba = list(reversed(tools_ab))
        req1 = {
            "model": "Qwen4-35B-A3B-Uncensored",
            "messages": [{"role": "user", "content": "Deterministic test prompt"}],
            "temperature": 0.0,
            "tools": tools_ab,
        }
        code1, hdr1, body1 = _http_json(f"{base}/v1/chat/completions", req1)
        assert code1 == 200
        assert hdr1["X-Cache"] == "MISS"
        assert backend.chat_calls == 1

        # Same request with reversed MCP tool order must hit deterministic response cache!
        req2 = {**req1, "tools": tools_ba}
        code2, hdr2, body2 = _http_json(f"{base}/v1/chat/completions", req2)
        assert code2 == 200
        assert hdr2["X-Cache"] == "HIT-RESPONSE"
        assert body2["choices"][0]["message"]["content"] == body1["choices"][0]["message"]["content"]
        assert backend.chat_calls == 1

        # Stats endpoint works in both JSON and HTML
        code_s, _, st = _http_json(f"{base}/cache/stats?format=json")
        assert code_s == 200
        assert st["metrics"]["resp_hits"] == 1
        with LOCAL_OPENER.open(f"{base}/cache/stats", timeout=5) as r:
            assert b"html" in r.read().lower()
    finally:
        proxy.shutdown()
        proxy.server_close()
        backend.close()


def test_e2e_single_flight_coalescing_and_429_backpressure(work_dir: Path) -> None:
    kv_dir = work_dir / "kv_slots"
    kv_dir.mkdir(parents=True, exist_ok=True)
    backend = _MockLlamaBackend(kv_dir, delay_s=0.35)
    proxy = cp.start_proxy_server(
        listen_host="127.0.0.1",
        listen_port=0,
        backend_host="127.0.0.1",
        backend_port=backend.port,
        cache_dir=work_dir,
        n_slots=1,
        max_queue=1,
    )
    proxy_port = proxy.server_address[1]
    t = threading.Thread(target=proxy.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{proxy_port}"
    try:
        # 1. Single-flight coalescing: 4 simultaneous identical deterministic requests -> only 1 backend call!
        payload = {
            "model": "Qwen4-35B-A3B-Uncensored",
            "messages": [{"role": "user", "content": "Coalesce me"}],
            "temperature": 0.0,
        }
        headers_out: list[str] = []
        lock = threading.Lock()

        def _call_det() -> None:
            _, hdrs, _ = _http_json(f"{base}/v1/chat/completions", payload)
            with lock:
                headers_out.append(hdrs.get("X-Cache", ""))

        threads = [threading.Thread(target=_call_det) for _ in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=10.0)

        assert backend.chat_calls == 1
        assert "MISS" in headers_out
        assert any("COALESCED" in h or "HIT-RESPONSE" in h for h in headers_out)

        # 2. 429 backpressure: n_slots=1, max_queue=1 -> 3 simultaneous non-deterministic requests -> >=1 gets HTTP 429
        statuses: list[int] = []

        def _call_rand(idx: int) -> None:
            req = urllib.request.Request(
                f"{base}/v1/chat/completions",
                data=json.dumps(
                    {
                        "model": "Qwen4-35B-A3B-Uncensored",
                        "messages": [{"role": "user", "content": f"Burst {idx}"}],
                        "temperature": 0.9,
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with LOCAL_OPENER.open(req, timeout=10) as r:
                    r.read()
                    st = r.status
            except urllib.error.HTTPError as he:
                st = he.code
            with lock:
                statuses.append(st)

        b_threads = [threading.Thread(target=_call_rand, args=(i,)) for i in range(4)]
        for th in b_threads:
            th.start()
        for th in b_threads:
            th.join(timeout=10.0)

        assert 200 in statuses
        assert 429 in statuses
    finally:
        proxy.shutdown()
        proxy.server_close()
        backend.close()
