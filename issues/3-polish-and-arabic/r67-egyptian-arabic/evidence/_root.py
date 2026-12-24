"""Find the Lightning checkout these scripts read: LIGHTNING_ROOT, or the repository this folder sits in."""
import os
import pathlib
import sys

ROOT = pathlib.Path(os.environ.get("LIGHTNING_ROOT") or next(
    p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").exists()))
os.environ.setdefault("LIGHTNING_TODAY", "2026-10-02")
os.environ.setdefault("LIGHTNING_PRICES_OFFLINE", "1")
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.chdir(ROOT)
