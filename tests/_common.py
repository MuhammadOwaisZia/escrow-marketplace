"""Shared bits for the test scripts: DSN handling and import path for app/escrow_lab.py."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

sys.path.insert(0, str(ROOT / "scripts"))
from pgtools import default_dsn  # noqa: E402  (same connection as the app: secrets.toml)

DEFAULT_DSN = default_dsn()


def parser(description: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--dsn", default=DEFAULT_DSN, help="connection string; default: the same one the app uses (secrets.toml)")
    return ap
