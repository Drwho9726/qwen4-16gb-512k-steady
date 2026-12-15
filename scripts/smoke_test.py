"""Quick latency, throughput (tok/s), cache telemetry, and Agent-API sanity check."""
import argparse
import json
import time
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def run_chat(base_url: str, prompt: str, max_tokens: int, reasoning_off: bool, effort: str | None) -> None:
    base = base_url.rstrip("/")
    with OPENER.open(f"{base}/v1/models", timeout=10) as r:
        models_obj = json.loads(r.read().decode("utf-8"))
    model_id = (models_obj.get("data") or [{}])[0].get("id", "Qwen4-35B-A3B-Uncensored")

    payload: dict = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.7 if reasoning_off else 1.0,
        "top_p": 0.8 if reasoning_off else 0.95,
        "stream": False,
    }
    if reasoning_off:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    elif effort:
        payload["reasoning_effort"] = effort

    req = urllib.request.Request(
        f"{base}/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with OPENER.open(req, timeout=300) as resp:
        x_cache = resp.headers.get("X-Cache", "N/A")
        res = json.loads(resp.read().decode("utf-8"))
    dt = time.time() - t0

    timings = res.get("timings", {})
    usage = res.get("usage", {})
    msg = res["choices"][0]["message"]
    print(f"=== Model: {model_id} | X-Cache: {x_cache} ===")
    if msg.get("reasoning_content"):
        print("[Thinking]:", msg["reasoning_content"][:300], "...\n")
    print(msg.get("content", ""))
    print("\n=== Performance ===")
    print(f"Wall time: {dt:.2f}s | Usage: {usage}")
    if timings:
        print(
            f"Prefill: {timings.get('prompt_per_second', 0):.2f} tok/s ({timings.get('prompt_n', 0)} tok) | "
            f"Decode: {timings.get('predicted_per_second', 0):.2f} tok/s ({timings.get('predicted_n', 0)} tok)"
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8090")
    ap.add_argument("--prompt", default="请用 Python 写一个支持断点续传的多线程下载器核心类，并简要说明边界条件。")
    ap.add_argument("--max-tokens", type=int, default=768)
    ap.add_argument("--no-think", action="store_true")
    ap.add_argument("--effort", default=None, help="Optional reasoning_effort (off/low/medium/high/xhigh)")
    args = ap.parse_args()
    run_chat(args.url, args.prompt, args.max_tokens, args.no_think, args.effort)
