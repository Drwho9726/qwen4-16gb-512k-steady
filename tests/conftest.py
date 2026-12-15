"""Shared pytest path setup and symlink-free temporary directory fixture."""
from __future__ import annotations

import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture
def work_dir() -> Iterator[Path]:
    """Provide an isolated temp directory without Windows symlink creation."""
    with tempfile.TemporaryDirectory(prefix="q4gw_test_") as td:
        yield Path(td)
