"""Fetch and summarize tensor byte footprints from a remote GGUF header via HTTP Range."""
import argparse
import struct
import urllib.request
from collections import defaultdict

SIMPLE_SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


class Reader:
    """Sequential binary buffer reader."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise EOFError(f"Need {n} bytes at {self.pos}, buffer len {len(self.data)}")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def u32(self) -> int:
        return struct.unpack("<I", self.read(4))[0]

    def u64(self) -> int:
        return struct.unpack("<Q", self.read(8))[0]

    def string(self) -> str:
        ln = self.u64()
        return self.read(ln).decode("utf-8", errors="replace")

    def skip_value(self, vtype: int) -> None:
        if vtype in SIMPLE_SIZES:
            self.read(SIMPLE_SIZES[vtype])
        elif vtype == 8:
            ln = self.u64()
            self.read(ln)
        elif vtype == 9:
            elem_type = self.u32()
            count = self.u64()
            if elem_type in SIMPLE_SIZES:
                self.read(SIMPLE_SIZES[elem_type] * count)
            else:
                for _ in range(count):
                    self.skip_value(elem_type)
        else:
            raise ValueError(f"Unknown GGUF value type: {vtype}")


def fetch_header(url: str, max_bytes: int) -> tuple[bytes, int]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Range": f"bytes=0-{max_bytes - 1}",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        content_range = resp.headers.get("Content-Range", "")
        total_size = int(content_range.split("/")[-1]) if "/" in content_range else 0
        return resp.read(), total_size


def summarize_gguf(url: str, header_mb: int = 8) -> None:
    data, total_size = fetch_header(url, header_mb * 1024 * 1024)
    r = Reader(data)
    magic = r.read(4)
    if magic != b"GGUF":
        raise ValueError(f"Invalid magic: {magic!r}")
    version = r.u32()
    n_tensors = r.u64()
    n_kv = r.u64()
    print(f"GGUF v{version} | tensors={n_tensors} | kv={n_kv} | total_bytes={total_size}")

    for _ in range(n_kv):
        _key = r.string()
        vtype = r.u32()
        r.skip_value(vtype)

    tensors = []
    for _ in range(n_tensors):
        name = r.string()
        n_dims = r.u32()
        dims = [r.u64() for _ in range(n_dims)]
        gtype = r.u32()
        offset = r.u64()
        tensors.append((name, dims, gtype, offset))

    alignment = 32
    data_start = ((r.pos + alignment - 1) // alignment) * alignment
    print(f"Header parsed: {r.pos} bytes (data_start={data_start})")

    tensors.sort(key=lambda x: x[3])
    groups = defaultdict(int)
    per_layer_exps = defaultdict(int)

    for i, (name, _dims, _gtype, off) in enumerate(tensors):
        next_off = tensors[i + 1][3] if i + 1 < len(tensors) else (total_size - data_start)
        sz = max(0, next_off - off)

        if "per_layer_token_embd" in name:
            groups["per_layer_token_embd (N-gram/PLE)"] += sz
        elif name.startswith("token_embd."):
            groups["token_embd"] += sz
        elif name.startswith("output"):
            groups["output (lm_head/norm)"] += sz
        elif "ffn_gate_exps" in name or "ffn_up_exps" in name or "ffn_down_exps" in name or "_exps." in name:
            groups["routed_experts (all layers)"] += sz
            parts = name.split(".")
            if len(parts) > 1 and parts[1].isdigit():
                per_layer_exps[int(parts[1])] += sz
        elif "shexp" in name or "ffn_gate_inp" in name:
            groups["shared_experts_and_routers"] += sz
        else:
            groups["attention_deltanet_norms_other"] += sz

    print("\n=== Component Byte Breakdown ===")
    non_ple = 0
    for k, v in sorted(groups.items(), key=lambda x: -x[1]):
        gib = v / (1024**3)
        gb = v / (1000**3)
        print(f"  {k:<36} {gib:6.2f} GiB  ({gb:6.2f} GB)")
        if "per_layer_token_embd" not in k:
            non_ple += v
    print(f"  {'CORE_TOTAL (excl. PLE)':<36} {non_ple/(1024**3):6.2f} GiB  ({non_ple/(1000**3):6.2f} GB)")
    if per_layer_exps:
        avg_exp = sum(per_layer_exps.values()) / len(per_layer_exps)
        print(
            f"\nRouted experts across {len(per_layer_exps)} layers: "
            f"avg {avg_exp/(1024**2):.1f} MiB/layer ({sum(per_layer_exps.values())/(1024**3):.2f} GiB total)"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--url",
        default="https://huggingface.co/heabsy/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/Qwen4-35B-A3B-Uncensored-HC-IQ3_S.gguf",
    )
    p.add_argument("--mb", type=int, default=8)
    args = p.parse_args()
    summarize_gguf(args.url, args.mb)
