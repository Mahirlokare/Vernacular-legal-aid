"""Reset and optionally rebuild the Qdrant collections."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.retrieval.qdrant_store import QdrantStore  # noqa: E402
from scripts.index_external_sources import index_external_sources  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset and rebuild Qdrant collections.")
    parser.add_argument("--include-user-docs", action="store_true", help="Also wipe user_documents collection.")
    args = parser.parse_args()

    store = QdrantStore()
    store.reset_collections(include_user_docs=args.include_user_docs, include_external=True)
    count = index_external_sources(store=store)
    print(f"Reset complete. Re-indexed {count} external legal sources.")


if __name__ == "__main__":
    main()
