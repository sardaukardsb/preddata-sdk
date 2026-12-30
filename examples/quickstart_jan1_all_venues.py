"""
Zero-API-key quickstart checking 2027-01-01 keyless Parquet samples across all 8 live venues.

Uses `DataClient(api_key=None)` to inspect `dt=YYYY-MM-01` catalog entries (`free_sample=True`),
downloads one hourly Parquet file per venue when listed, and prints verified DuckDB row counts.
If run before January 1, 2027 01:07 UTC (before any `dt=2027-01-01` hourly file is published),
falls back explicitly to the keyless `polymarket_us/series` metadata Parquet file.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

from preddata import DataClient

ALL_8_VENUE_TARGETS: tuple[tuple[str, str], ...] = (
    ("polymarket", "trades"),
    ("polymarket_us", "trades"),
    ("kalshi", "trades"),
    ("hyperliquid", "trades"),
    ("hyperliquid_hip3", "asset_ctxs"),
    ("hyperliquid_perps", "asset_ctxs"),
    ("hyperliquid_spot", "trades"),
    ("popdex", "book_snapshots"),
)


def _escape_path(path: Path) -> str:
    return path.as_posix().replace("'", "''")


def summarize_parquet(con: duckdb.DuckDBPyConnection, path: Path) -> tuple[int, list[str]]:
    escaped = _escape_path(path)
    row_count = int(
        con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{escaped}', hive_partitioning=False)"
        ).fetchone()[0]
    )
    cols = [
        str(row[0])
        for row in con.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{escaped}', hive_partitioning=False)"
        ).fetchall()
    ]
    return row_count, cols


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify keyless 1st-of-month Parquet samples across all 8 live venues."
    )
    parser.add_argument(
        "--month",
        default="2027-01",
        help="Target sample month (YYYY-MM, maps to dt=YYYY-MM-01).",
    )
    parser.add_argument(
        "--hour",
        default="00",
        help="Preferred UTC hour partition to download (00..23).",
    )
    parser.add_argument(
        "--cache-dir",
        default=".preddata_cache",
        help="Local cache directory for downloaded Parquet files.",
    )
    args = parser.parse_args()

    dt = args.month if len(args.month) == 10 else f"{args.month}-01"
    hour_token = f"hr={args.hour.zfill(2)}"
    client = DataClient(api_key=None, cache_dir=args.cache_dir)

    con = duckdb.connect()
    downloaded_any = False
    try:
        for venue, dataset in ALL_8_VENUE_TARGETS:
            prefix = f"normalized/venue={venue}/dataset={dataset}/dt={dt}/"
            entries = client.list_catalog(prefix=prefix)
            free_entries = [e for e in entries if e.get("free_sample") is True]
            if not free_entries:
                print(f"[{venue}:{dataset}] no free_sample=true files listed yet for dt={dt}")
                continue

            preferred = [e for e in free_entries if hour_token in str(e.get("key", ""))]
            chosen = preferred[0] if preferred else sorted(free_entries, key=lambda e: str(e.get("key", "")))[0]
            local_path = client.download_key(str(chosen["key"]))
            rows, cols = summarize_parquet(con, local_path)
            downloaded_any = True
            print(
                f"[{venue}:{dataset}] {chosen['key']} | "
                f"{int(chosen.get('size_bytes', 0)):,} bytes | "
                f"{rows:,} rows | {len(cols)} cols ({', '.join(cols[:5])})"
            )

        if not downloaded_any:
            print(
                f"\nNo dt={dt} hourly free samples listed yet. "
                "Falling back explicitly to keyless historical/venue=polymarket_us/dataset=series/."
            )
            series_files = client.download_historical("polymarket_us", "series", max_files=1)
            if not series_files:
                print("[polymarket_us:series] catalog returned no files.")
                return
            escaped = _escape_path(series_files[0])
            rows, distinct_slugs = con.execute(
                f"SELECT COUNT(*), COUNT(DISTINCT slug) "
                f"FROM read_parquet('{escaped}', hive_partitioning=False)"
            ).fetchone()
            print(
                f"[polymarket_us:series] {series_files[0].name} | "
                f"{series_files[0].stat().st_size:,} bytes | "
                f"{int(rows):,} rows | {int(distinct_slugs):,} distinct slugs"
            )
    finally:
        con.close()


if __name__ == "__main__":
    main()
