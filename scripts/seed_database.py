"""Import the sample MongoDB collections from pharmacy_database/ into MongoDB.

Usage:
    python -m scripts.seed_database
    python -m scripts.seed_database --drop
    python -m scripts.seed_database --data-dir pharmacy_database
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bson.json_util import loads as bson_loads

from database.mongo_connection import close_database, get_database

DEFAULT_DATA_DIR = PROJECT_ROOT / "pharmacy_database"
FILE_PREFIX = "pharmacy_decision_support."


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Seed MongoDB collections from MongoDB Extended JSON files in "
            "pharmacy_database/."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing pharmacy_decision_support.<collection>.json files.",
    )
    parser.add_argument(
        "--drop",
        action="store_true",
        help="Drop each target collection before importing its seed documents.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of documents to insert per batch (default: 1000).",
    )
    return parser.parse_args()


def _collection_name_from_file(path: Path) -> str:
    stem = path.stem
    if stem.startswith(FILE_PREFIX):
        return stem[len(FILE_PREFIX) :]
    return stem


def _load_documents(path: Path) -> list[dict]:
    raw_text = path.read_text(encoding="utf-8").strip()
    if not raw_text:
        return []

    parsed = bson_loads(raw_text)
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        return [parsed]
    raise ValueError(f"Unexpected JSON structure in {path.name}")


def seed_database(
    data_dir: Path = DEFAULT_DATA_DIR,
    drop: bool = False,
    batch_size: int = 1000,
) -> None:
    if not data_dir.is_dir():
        raise SystemExit(f"Seed directory not found: {data_dir}")
    if batch_size <= 0:
        raise SystemExit("--batch-size must be a positive integer.")

    json_files = sorted(
        path for path in data_dir.glob("*.json") if path.is_file()
    )
    if not json_files:
        raise SystemExit(f"No .json files found in {data_dir}")

    database = get_database()
    print(f"Connected to MongoDB database: {database.name}")
    print(f"Seed directory: {data_dir}")
    print()

    imported_collections = 0
    skipped_collections = 0
    total_documents = 0

    try:
        for file_path in json_files:
            collection_name = _collection_name_from_file(file_path)
            collection = database[collection_name]

            existing_count = collection.estimated_document_count()
            if existing_count > 0 and not drop:
                print(
                    f"[SKIP]   {collection_name:28s} "
                    f"({existing_count:,} existing docs; use --drop to replace)"
                )
                skipped_collections += 1
                continue

            documents = _load_documents(file_path)
            if drop:
                collection.drop()

            if not documents:
                print(f"[EMPTY]  {collection_name:28s} (0 docs)")
                continue

            inserted = 0
            for start in range(0, len(documents), batch_size):
                chunk = documents[start : start + batch_size]
                collection.insert_many(chunk, ordered=False)
                inserted += len(chunk)

            imported_collections += 1
            total_documents += inserted
            print(f"[IMPORT] {collection_name:28s} ({inserted:,} docs)")
    finally:
        close_database()

    print()
    print(
        f"Done. Imported {total_documents:,} document(s) across "
        f"{imported_collections} collection(s); skipped {skipped_collections}."
    )


def main() -> None:
    args = _parse_args()
    seed_database(
        data_dir=args.data_dir,
        drop=args.drop,
        batch_size=args.batch_size,
    )


if __name__ == "__main__":
    main()
