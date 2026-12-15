"""Automated A/B launcher and tok/s + VRAM profiler for Qwen4-35B-A3B on 16GB NVIDIA GPUs."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXE = ROOT / "bin" / "llama.cpp" / "llama-server.exe"
DEFAULT_MODEL = ROOT / "models" / "Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf"
DEFAULT_LOG_DIR = ROOT / "logs"
DEFAULT_PORT = 18080
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# ~350-token prompt to measure cold prefill and multi-paragraph decode
PROMPT = (
    "你是一个资深系统性能工程师。请围绕在 16GB 显存消费级 NVIDIA GPU 与 32GB DDR5 系统内存主机上"
    "部署 Qwen4-35B-A3B Mixture-of-Experts 模型，详细分析以下四个关键工程问题：\n"
    "1. 为什么在 16GB 显存接近满载时，把少数冷门路由专家留在系统内存，比在 Windows WDDM 下触发隐式统一内存换页更稳定、吞吐更高？\n"
    "2. Gated DeltaNet 混合线性注意力架构在长上下文（32K-64K）场景下为什么比传统纯全注意力模型极其节省 KV Cache 显存？\n"
    "3. 内嵌 Multi-Token Prediction (MTP) 草稿头在激活参数只有 3B 的稀疏模型中，受限于 PCIe 还是显存带宽？什么时候能正收益提速，什么时候会因为挤占显存而反拖慢速度？\n"
    "4. 请给出一个简短但完整的 Python 线程安全 LRU 缓存类示例，用于按专家 ID 缓存并淘汰权重块。"
)


def query_gpu_mem() -> tuple[int, int]:
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader,nounits"],
        text=True,
    )
    used_mib, free_mib = [int(x.strip()) for x in out.strip().splitlines()[0].split(",")]
    return used_mib, free_mib


def wait_health(base_url: str, proc: subprocess.Popen, timeout_s: int = 180) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if proc.poll() is not None:
            return False
        try:
            with LOCAL_OPENER.open(f"{base_url}/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1.0)
    return False


def run_completion(base_url: str, max_tokens: int = 200, enable_thinking: bool = False) -> dict:
    payload = {
        "model": "bench",
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": max_tokens,
        "temperature": 0.7 if not enable_thinking else 1.0,
        "top_p": 0.8 if not enable_thinking else 0.95,
        "stream": False,
        "cache_prompt": False,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with LOCAL_OPENER.open(req, timeout=180) as r:
        res = json.loads(r.read().decode("utf-8"))
    dt = time.time() - t0
    tim = res.get("timings", {})
    return {
        "wall_s": dt,
        "pp_tok_s": tim.get("prompt_per_second", 0.0),
        "pp_n": tim.get("prompt_n", 0),
        "tg_tok_s": tim.get("predicted_per_second", 0.0),
        "tg_n": tim.get("predicted_n", 0),
    }


def bench_one(
    name: str,
    extra_args: list[str],
    extra_env: dict[str, str],
    exe_path: Path,
    model_path: Path,
    log_dir: Path,
    port: int,
    threads: int,
) -> dict:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"bench_{name}.log"
    stdio_path = log_dir / f"bench_{name}.stdio.log"
    env = os.environ.copy()
    env.update(extra_env)

    base_args = [
        str(exe_path),
        "-m",
        str(model_path),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-ngl",
        "999",
        "-fit",
        "off",
        "-fa",
        "on",
        "-ctk",
        "q8_0",
        "-ctv",
        "q8_0",
        "-kvu",
        "-c",
        "32768",
        "-np",
        "1",
        "-t",
        str(threads),
        "-tb",
        str(threads),
        "--prio",
        "2",
        "--prio-batch",
        "2",
        "--poll",
        "0",
        "--poll-batch",
        "0",
        "-b",
        "2048",
        "-ub",
        "1024",
        "--jinja",
        "--log-file",
        str(log_path),
    ] + extra_args

    vram_before, _ = query_gpu_mem()
    with open(stdio_path, "wb") as stdio_f:
        proc = subprocess.Popen(base_args, env=env, stdout=stdio_f, stderr=subprocess.STDOUT)
        base_url = f"http://127.0.0.1:{port}"
        try:
            if not wait_health(base_url, proc, timeout_s=180):
                return {"name": name, "ok": False, "error": f"Exit {proc.returncode}; see {stdio_path}"}
            _ = run_completion(base_url, max_tokens=16, enable_thinking=False)
            res = run_completion(base_url, max_tokens=200, enable_thinking=False)
            vram_used, vram_free = query_gpu_mem()
            return {
                "name": name,
                "ok": True,
                "vram_used_mib": vram_used,
                "vram_free_mib": vram_free,
                "vram_delta_mib": vram_used - vram_before,
                **res,
            }
        except Exception as exc:
            return {"name": name, "ok": False, "error": str(exc)}
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
            time.sleep(2.0)


def build_benchmark_configs() -> list[tuple[str, list[str], dict[str, str]]]:
    return [
        (
            "1_static_ncmoe7_mmap",
            ["-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU,blk\.40\..*=CPU", "-ncmoe", "7", "-lm", "mmap", "-lzm", "auto"],
            {"GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1"},
        ),
        (
            "2_static_ncmoe7_lm_none",
            ["-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU,blk\.40\..*=CPU", "-ncmoe", "7", "-lm", "none"],
            {"GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1"},
        ),
        (
            "3_static_ncmoe5_lm_none",
            ["-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU,blk\.40\..*=CPU", "-ncmoe", "5", "-lm", "none"],
            {"GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1"},
        ),
        (
            "4_static_ncmoe5_mmq",
            ["-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU,blk\.40\..*=CPU", "-ncmoe", "5", "-lm", "none"],
            {"GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1", "GGML_CUDA_FORCE_MMQ": "1"},
        ),
        (
            "5_static_ncmoe8_mtp2",
            ["-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU", "-ncmoe", "8", "-lm", "none", "--spec-type", "draft-mtp", "--spec-draft-n-max", "2"],
            {"GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1", "GGML_CUDA_FORCE_MMQ": "1"},
        ),
        (
            "6_cache_ncmoe16_1800_cpushare85",
            [
                "-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU",
                "-ncmoe", "16", "--moe-cache-mib", "1800", "--moe-cache-cpu-share", "0.85",
                "-lm", "none",
                "--spec-type", "draft-mtp", "--spec-draft-n-max", "2",
            ],
            {"GGML_CUDA_FORCE_MMQ": "1", "GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1"},
        ),
        (
            "7_cache_ncmoe18_3100_cpushare85",
            [
                "-ot", r"token_embd\.weight=CPU,per_layer_token_embd=CPU",
                "-ncmoe", "18", "--moe-cache-mib", "3100", "--moe-cache-cpu-share", "0.85",
                "-lm", "none",
                "--spec-type", "draft-mtp", "--spec-draft-n-max", "2",
            ],
            {"GGML_CUDA_FORCE_MMQ": "1", "GGML_CUDA_GRAPH_OPT": "1", "GGML_CUDA_REGISTER_HOST": "1"},
        ),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description="Run local A/B benchmark matrix against llama-server")
    ap.add_argument("--exe", default=str(DEFAULT_EXE), help="Path to llama-server executable")
    ap.add_argument("--model", default=str(DEFAULT_MODEL), help="Path to GGUF model file")
    ap.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR), help="Directory for benchmark logs")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="Temporary port for benchmark server")
    ap.add_argument("--threads", type=int, default=8, help="Physical CPU core count for -t/-tb")
    ap.add_argument("--filter", default="", help="Only run configs whose name contains this substring")
    args = ap.parse_args()

    exe_path = Path(args.exe)
    model_path = Path(args.model)
    log_dir = Path(args.log_dir)

    if not exe_path.exists():
        print(f"[ERROR] llama-server not found: {exe_path}")
        return 1
    if not model_path.exists():
        print(f"[ERROR] model not found: {model_path}")
        return 1

    configs = build_benchmark_configs()
    if args.filter:
        configs = [c for c in configs if args.filter in c[0]]

    results = []
    for name, c_args, c_env in configs:
        print(f"\n>>> Benchmarking: {name}", flush=True)
        res = bench_one(name, c_args, c_env, exe_path, model_path, log_dir, args.port, max(1, args.threads))
        results.append(res)
        print("   ", res, flush=True)

    print("\n=== SUMMARY ===")
    for r in results:
        if r.get("ok"):
            print(
                f"{r['name']:<32} | VRAM={r['vram_used_mib']} MiB (free={r['vram_free_mib']}) | "
                f"Prefill({r['pp_n']})={r['pp_tok_s']:.1f} tok/s | Decode({r['tg_n']})={r['tg_tok_s']:.1f} tok/s | Wall={r['wall_s']:.2f}s"
            )
        else:
            print(f"{r['name']:<32} | FAILED: {r.get('error')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
