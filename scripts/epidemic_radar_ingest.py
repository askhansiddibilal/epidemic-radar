#!/usr/bin/env python3
"""Run policy-gated Epidemic Radar sequence metadata ingestion."""

import argparse
import json
import lzma
import os
import sys
from pathlib import Path

# Make the repository package importable when this file is run directly.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from epidemic_radar.ingestion.policy import SourcePolicyError
from epidemic_radar.ingestion.registry import SourceRegistryError
from epidemic_radar.ingestion.runner import run_registered_ingestion


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a registered Epidemic Radar ingestion source."
    )
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Explicitly authorize database writes. Default is dry-run.",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Allow valid records to be written when some rows are rejected.",
    )
    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be positive.")

    if args.allow_partial and not args.write:
        parser.error("--allow-partial requires --write.")

    mongo_uri = os.getenv(
        "MONGODB_URI",
        "mongodb://127.0.0.1:27017",
    )

    client = MongoClient(
        mongo_uri,
        serverSelectionTimeoutMS=5000,
    )

    try:
        client.admin.command("ping")
        database = client["epidemic_radar"]

        report = run_registered_ingestion(
            database,
            args.source_id,
            limit=args.limit,
            seed=args.seed,
            dry_run=not args.write,
            allow_partial=args.allow_partial,
        )

        summary = {key: value for key, value in report.items() if key != "records"}

        print(json.dumps(summary, indent=2, default=str))

        if report["recordsRejected"]:
            return 2

        return 0

    except (
        PyMongoError,
        requests.RequestException,
        SourcePolicyError,
        SourceRegistryError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        OSError,
        EOFError,
        lzma.LZMAError,
    ) as error:
        print(
            json.dumps(
                {
                    "status": "blocked_or_failed",
                    "errorType": type(error).__name__,
                    "error": str(error),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
