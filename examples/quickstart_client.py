"""Minimal zero-dependency client example for qwen4-local-swarm-gateway (PolyStrata & legacy llama.cpp)."""
from __future__ import annotations

import argparse
import json
import urllib.request

# Always bypass system proxy for local loopback requests (127.0.0.1).
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_json(url: str, timeout: float = 5.0) -> dict:
    with LOCAL_OPENER.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def post_chat(base_url: str, prompt: str, max_tokens: int = 128) -> tuple[str, dict]:
    payload = {
        "model": "Qwen4-35B-A3B-Uncensored",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer sk-local"},
    )
    with LOCAL_OPENER.open(req, timeout=120.0) as resp:
        x_cache = resp.headers.get("X-Cache", "N/A")
        return x_cache, json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect local gateway status or run a sample completion")
    ap.add_argument("--url", default="http://127.0.0.1:8090", help="Service base URL")
    ap.add_argument("--chat", default="", help="Optional prompt to send to /v1/chat/completions")
    args = ap.parse_args()
    base = args.url.rstrip("/")

    health = get_json(f"{base}/health")
    models = get_json(f"{base}/v1/models")
    print("Health:", health)
    print("Models:", [m.get("id") for m in (models.get("data") or [])])

    # PolyStrata exposes /props; legacy llama.cpp gateway exposes /agent/config and /cache/stats
    try:
        props = get_json(f"{base}/props", timeout=3.0)
        dgs = props.get("default_generation_settings") or {}
        print("PolyStrata Props: n_ctx=", dgs.get("n_ctx") or props.get("n_ctx"), "| slots=", props.get("total_slots"))
    except Exception:
        try:
            cfg = get_json(f"{base}/agent/config", timeout=3.0)
            stats = get_json(f"{base}/cache/stats?format=json", timeout=3.0)
            print("Legacy Gateway Model:", cfg.get("model_id"), "| Context:", cfg.get("context_window"))
            print("Swarm:", stats.get("swarm"))
        except Exception:
            pass

    if args.chat:
        x_cache, res = post_chat(base, args.chat)
        msg = (res.get("choices") or [{}])[0].get("message", {})
        print(f"\n[X-Cache: {x_cache}]\n{msg.get('content', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
