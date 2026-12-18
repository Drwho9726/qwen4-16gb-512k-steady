"""Repository hygiene, encoding/CRLF enforcement, and generic secret/path leak checks."""
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_PATTERNS = [
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"/(?:home|Users)/[^\s]+"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"github_pat_|ghp_|gho_|ghu_|ghs_"),
    re.compile(r"\bsk-(?!local\b)[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?<!\d)(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?!\d)"),
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
]

TEXT_EXTENSIONS = {".py", ".md", ".bat", ".ps1", ".txt", ".yml", ".yaml", ".toml", ".cff", ".json"}


def test_all_bat_files_are_crlf_and_no_bom() -> None:
    bat_files = list(REPO_ROOT.rglob("*.bat"))
    assert len(bat_files) >= 6, "Expected root and scripts/*.bat launcher files"
    for p in bat_files:
        raw = p.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM found in {p.relative_to(REPO_ROOT)}"
        without_crlf = raw.replace(b"\r\n", b"")
        assert b"\n" not in without_crlf, f"Bare LF found in {p.relative_to(REPO_ROOT)}"
        assert b"\r\n" in raw, f"No CRLF lines found in {p.relative_to(REPO_ROOT)}"


def test_no_sensitive_local_paths_emails_or_tokens() -> None:
    self_path = Path(__file__).resolve()
    for p in REPO_ROOT.rglob("*"):
        if not p.is_file() or p.resolve() == self_path:
            continue
        if any(part in {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"} for part in p.parts):
            continue
        if p.suffix.lower() not in TEXT_EXTENSIONS and p.name not in {".gitignore", ".editorconfig", ".gitattributes"}:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for pat in FORBIDDEN_PATTERNS:
            assert not pat.search(text), f"Forbidden pattern {pat.pattern!r} found in {p.relative_to(REPO_ROOT)}"


def test_runtime_directories_exclude_large_or_private_artifacts() -> None:
    assert not (REPO_ROOT / "backups").exists(), "Local backups/ directory must not exist in open-source repo"
    forbidden_exts = {".gguf", ".bin", ".exe", ".dll", ".log", ".mct", ".prof", ".safetensors"}
    for sub in ("models", "bin", "bin/polystrata", "bin/llama.cpp", "bin/ffmpeg", "cache", "logs"):
        d = REPO_ROOT / sub
        assert d.is_dir(), f"Missing runtime placeholder directory: {sub}"
        for p in d.rglob("*"):
            if p.is_file():
                assert p.suffix.lower() not in forbidden_exts, f"Runtime artifact leaked in repo: {p.relative_to(REPO_ROOT)}"
                assert p.name not in {"expert_profile.json", "polystrata_runtime.json", "cache_index.json"}
