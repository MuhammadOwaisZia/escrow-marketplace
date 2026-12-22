"""Shared bits for the test scripts: DSN handling and import path for app/escrow_lab.py."""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

DEFAULT_DSN = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/escrow")


def parser(description: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--dsn", default=DEFAULT_DSN, help="PostgreSQL connection string (or set DATABASE_URL)")
    return ap
