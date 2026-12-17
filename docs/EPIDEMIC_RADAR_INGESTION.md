# Epidemic Radar ingestion architecture

## Current components

- `MongoSourceRegistry` resolves source definitions by `sourceId`.
- `validate_source_for_ingestion` enforces source type, technical status,
  policy approval, explicit enablement, HTTPS, adapter and format.
- `download_nextstrain_metadata` streams XZ-compressed TSV metadata and uses
  seeded reservoir sampling.
- `NextstrainAdapter` maps provider metadata into the canonical record model.
- `IngestionPipeline` validates and normalizes records and reports rejected rows.
- `MongoIngestionStore` writes using source-aware `sourceRecordId` identity.

## Command

The CLI defaults to dry-run mode:

```bash
.venv-epidemic/bin/python scripts/epidemic_radar_ingest.py \
  --source-id nextstrain-covid19-open-metadata \
  --limit 1000 \
  --seed 42
```

Database writes require the explicit `--write` option. Partial writes require
the additional `--allow-partial` option.

## Source policy

A source must have:
- `technicalStatus` equal to `verified` or `available`
- `policyStatus` equal to `approved`
- `automaticIngestionEnabled` equal to the boolean `true`

The current Nextstrain registry entry does not satisfy these conditions.
This is intentional. The CLI must reject it before making an HTTP request.

The registry seeder preserves existing technical and policy decisions.
It does not approve a source or enable ingestion.

## Sampling and interpretation

Reservoir sampling selects a reproducible bounded sample while reading the
source stream. The sample is not an epidemiologically representative sample
and must not be used to estimate prevalence, incidence, or outbreak size.

The downloader enforces these default resource limits:
- Maximum compressed response: 100 MB.
- Maximum decompressed TSV data: 1 GB.
- Maximum TSV data rows processed: 5 million.

Exceeding a limit aborts the download; the importer does not silently treat a
truncated dataset as complete. UTF-8 decoding is strict, and redirects are
disabled. Downloads are restricted to the approved `data.nextstrain.org`
hostname over HTTPS on the standard port.

The downloader also applies a 600-second default processing deadline and
checks it during streaming and row processing. This is a cooperative deadline:
a currently blocked network operation can remain subject to its socket timeout.
It is not a strict real-time execution guarantee.

These safeguards do not establish that a source is legally approved.
Source licensing, attribution, redistribution terms, and usage permissions
must still be reviewed independently before ingestion is enabled.

## Database safety

The new store uses `sourceRecordId` and refuses the legacy unique
`(pathogenId, accession)` index. Existing indexes must be reviewed and migrated
separately before any live writes.

No GISAID integration is enabled by this workflow.
