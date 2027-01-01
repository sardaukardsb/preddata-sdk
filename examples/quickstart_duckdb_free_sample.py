"""
Zero-API-key DuckDB quickstart over Sardaukar Data's free 1st-of-month samples (`dt=YYYY-MM-01`).

Covers seven venues with the book_snapshots dataset (Polymarket Global, Polymarket US,
Hyperliquid HIP-4, Hyperliquid HIP-3, Hyperliquid Main-Dex Perps, Hyperliquid Spot, PopDEX).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

import duckdb

from preddata import DataClient

BOOK_TARGETS = [
    ("polymarket", "book_snapshots"),
    ("polymarket_us", "book_snapshots"),
    ("hyperliquid", "book_snapshots"),
    ("hyperliquid_hip3", "book_snapshots"),
    ("hyperliquid_perps", "book_snapshots"),
    ("hyperliquid_spot", "book_snapshots"),
    ("popdex", "book_snapshots"),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Query free 1st-of-month Parquet samples with DuckDB.")
    parser.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"), help="Sample month (YYYY-MM, maps to YYYY-MM-01).")
    parser.add_argument("--hour", default="00", help="UTC hour partition to fetch (00..23).")
    args = parser.parse_args()

    client = DataClient(api_key=None)  # Zero API key required on dt=YYYY-MM-01
    con = duckdb.connect()
    try:
        for venue, dataset in BOOK_TARGETS:
            paths = client.download_free_sample(venue, dataset, args.month, hours=[args.hour])
            if not paths:
                print(f"[{venue}] No partitions published yet for {args.month}-01 hr={args.hour}.")
                continue
            path_list = ", ".join(f"'{p.as_posix().replace(chr(39), chr(39)*2)}'" for p in paths)
            row_count = con.execute(
                f"SELECT COUNT(*) FROM read_parquet([{path_list}])"
            ).fetchone()[0]
            schema_cols = [
                r[0]
                for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet([{path_list}])").fetchall()
            ]
            print(f"[{venue}] {len(paths)} file(s), {row_count:,} rows | cols={schema_cols[:6]}...")
    finally:
        con.close()


if __name__ == "__main__":
    main()
