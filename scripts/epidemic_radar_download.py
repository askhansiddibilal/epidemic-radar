#!/usr/bin/env python3
"""Import a bounded Nextstrain COVID-19 metadata sample into Epidemic Radar."""

import argparse
import csv
import lzma
import io
import os
import uuid
from datetime import datetime, timezone

import requests
from pymongo import MongoClient, UpdateOne

MONGO_URI = os.getenv(
    "MONGODB_URI",
    "mongodb://127.0.0.1:27017",
)

DATABASE_NAME = "epidemic_radar"
COLLECTION_NAME = "sequence_records"

PATHOGEN_ID = "covid19"
SOURCE_NAME = "Nextstrain"

SOURCE_URL = (
    "https://data.nextstrain.org/files/ncov/open/100k/metadata.tsv.xz"
)

FIELD_MAP = {
    "strain": "strain",
    "date": "COLLECTION_DATE",
    "country": "COUNTRY",
    "division": "division",
    "pango_lineage": "pango_lineage",
    "Nextstrain_clade": "clade",
    "host": "host",
}


def utc_now():
    return datetime.now(timezone.utc)


def parse_year(raw_date):
    if not raw_date:
        return None

    try:
        year = int(str(raw_date).strip()[:4])
        return year if 1900 <= year <= 2100 else None
    except (ValueError, TypeError):
        return None


def download_records(limit, run_id):
    print(f"Downloading metadata from {SOURCE_NAME}...")

    response = requests.get(
        SOURCE_URL,
        timeout=300,
        headers={"User-Agent": "EpidemicRadar/0.1"},
    )
    response.raise_for_status()

    print(f"Downloaded {len(response.content):,} compressed bytes.")

    decompressed = lzma.decompress(response.content)

    text_stream = io.TextIOWrapper(
        io.BytesIO(decompressed),
        encoding="utf-8",
        errors="replace",
    )

    reader = csv.DictReader(text_stream, delimiter="\t")

    records = []
    fetched_at = utc_now()

    for row in reader:
        accession = (
            row.get("accession")
            or row.get("strain")
            or ""
        ).strip()

        if not accession or accession in ("?", "N/A"):
            continue

        record = {
            "pathogenId": PATHOGEN_ID,
            "accession": accession,
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URL,
            "sourceAccession": accession,
            "fetchedAt": fetched_at,
            "ingestionRunId": run_id,
            "excluded": False,
        }

        for source_field, target_field in FIELD_MAP.items():
            value = (row.get(source_field) or "").strip()

            if value and value not in (
                "?", "N/A", "unknown", "Unknown", "XXXX-XX-XX"
            ):
                record[target_field] = value

        country = record.get("COUNTRY", "")
        record["COUNTRY_ONLY"] = country
        record["country"] = country

        collection_date = record.get("COLLECTION_DATE", "")
        year = parse_year(collection_date)

        if year:
            record["YEAR"] = year
            record["DATE"] = year

        records.append(record)

        if len(records) >= limit:
            break

    return records


def main():
    parser = argparse.ArgumentParser(
        description="Import a small Nextstrain sample into Epidemic Radar."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum records to import (default: 100; maximum: 5000).",
    )
    args = parser.parse_args()

    if not 1 <= args.limit <= 5000:
        parser.error("--limit must be between 1 and 5000.")

    run_id = str(uuid.uuid4())
    started_at = utc_now()

    client = MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=5000,
    )

    try:
        client.admin.command("ping")

        database = client[DATABASE_NAME]
        records_collection = database[COLLECTION_NAME]
        runs_collection = database["ingestion_runs"]

        records_collection.create_index(
            [("pathogenId", 1), ("accession", 1)],
            unique=True,
            name="unique_pathogen_accession",
        )

        runs_collection.insert_one({
            "runId": run_id,
            "pathogenId": PATHOGEN_ID,
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_URL,
            "status": "running",
            "requestedLimit": args.limit,
            "startedAt": started_at,
        })

        try:
            records = download_records(args.limit, run_id)

            if not records:
                raise RuntimeError(
                    "No valid records were found in the downloaded dataset."
                )

            operations = []

            for record in records:
                operations.append(
                    UpdateOne(
                        {
                            "pathogenId": record["pathogenId"],
                            "accession": record["accession"],
                        },
                        {
                            "$set": record,
                            "$setOnInsert": {
                                "createdAt": started_at,
                            },
                        },
                        upsert=True,
                    )
                )

            result = records_collection.bulk_write(
                operations,
                ordered=False,
            )

            completed_at = utc_now()

            runs_collection.update_one(
                {"runId": run_id},
                {
                    "$set": {
                        "status": "completed",
                        "recordsProcessed": len(records),
                        "inserted": result.upserted_count,
                        "modified": result.modified_count,
                        "completedAt": completed_at,
                    }
                },
            )

            print("\nEpidemic Radar ingestion completed.")
            print(f"Pathogen: {PATHOGEN_ID}")
            print(f"Source: {SOURCE_NAME}")
            print(f"Records processed: {len(records)}")
            print(f"Inserted: {result.upserted_count}")
            print(f"Modified: {result.modified_count}")
            print(f"Run ID: {run_id}")
            print(
                "Sampling: first valid records; "
                "not a representative epidemiological sample."
            )

        except Exception as error:
            runs_collection.update_one(
                {"runId": run_id},
                {
                    "$set": {
                        "status": "failed",
                        "error": str(error),
                        "completedAt": utc_now(),
                    }
                },
            )
            raise

    finally:
        client.close()


if __name__ == "__main__":
    main()
