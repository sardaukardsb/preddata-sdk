"""Run with python -m preddata.quickstart. No Sardaukar API key is used."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from preddata import DataClient

TARGETS = (
    ("polymarket", "trades"),
    ("polymarket_us", "trades"),
    ("kalshi", "trades"),
    ("hyperliquid", "trades"),
    ("hyperliquid_hip3", "asset_ctxs"),
    ("hyperliquid_perps", "asset_ctxs"),
    ("hyperliquid_spot", "trades"),
    ("popdex", "book_snapshots"),
)


def _sample_day(value: str) -> str:
    try:
        day = date.fromisoformat(value + "-01" if len(value) == 7 else value)
    except ValueError:
        day = None
    if day is None or day.day != 1 or value not in (day.isoformat()[:7], day.isoformat()):
        raise argparse.ArgumentTypeError("Use YYYY-MM or YYYY-MM-01.")
    return day.isoformat()


def _rows(path: Path) -> int:
    parquet = pq.ParquetFile(path)
    try:
        rows = parquet.metadata.num_rows
        if not rows or next(parquet.iter_batches(batch_size=1), None) is None:
            raise ValueError(f"Empty Parquet sample: {path.name}")
    finally:
        parquet.close()
    with duckdb.connect() as con:
        count = con.execute(
            "SELECT count(*) FROM read_parquet(?, hive_partitioning=false)", [str(path)]
        ).fetchone()[0]
    if count != rows:
        raise ValueError(f"Parquet row count mismatch: {path.name}")
    return rows


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Read free first-of-month Parquet samples.")
    parser.add_argument("--month", type=_sample_day, default=datetime.now(timezone.utc).strftime("%Y-%m"))
    parser.add_argument("--hour", type=int, choices=range(24), help="Only use this UTC hour (0-23).")
    parser.add_argument("--cache-dir", default=".preddata_cache")
    parser.add_argument("--all-venues", action="store_true", help="Read one file per venue.")
    parser.add_argument("--require-all", action="store_true",
                        help="Force fresh downloads and fail if any requested sample is missing.")
    args = parser.parse_args(argv)
    client = DataClient(api_key=None, cache_dir=args.cache_dir)
    targets = TARGETS if args.all_venues else TARGETS[:1]
    downloaded = 0
    for venue, dataset in targets:
        prefix = f"normalized/venue={venue}/dataset={dataset}/dt={args.month}/"
        if args.hour is not None:
            prefix += f"hr={args.hour:02d}/"
        files = [
            entry for entry in client.list_catalog(prefix)
            if entry.get("free_sample") is True and entry["key"].startswith(prefix)
            and entry["key"].endswith(".parquet") and entry["size_bytes"] > 0
        ]
        if not files:
            print(f"No free file listed for {prefix}")
            continue
        entry = min(files, key=lambda item: (item["size_bytes"], item["key"]))
        path = client.download_key(entry["key"], force=args.require_all)
        if path.stat().st_size != entry["size_bytes"]:
            raise ValueError(f"Download size differs from the catalog for {entry['key']}")
        print(f"{entry['key']} | {entry['size_bytes']:,} bytes | {_rows(path):,} rows")
        downloaded += 1

    print(f"First-of-month samples read: {downloaded}/{len(targets)}")
    if args.require_all and downloaded != len(targets):
        raise SystemExit("Missing required first-of-month samples.")
    if not downloaded:
        print("Showing Polymarket US series metadata only. No tick data was downloaded.")
        series = client.download_historical("polymarket_us", "series", max_files=1)
        if not series:
            raise SystemExit("The series catalog is empty.")
        print(f"Polymarket US series metadata | {_rows(series[0]):,} rows")


if __name__ == "__main__":
    main()
