"""
Zero-API-key Polars quickstart over Sardaukar Data's free 1st-of-month samples (`dt=YYYY-MM-01`).

Requires optional extra: `pip install "preddata-sdk[polars]"` (or `pip install polars`).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from preddata import DataClient


def main() -> None:
    try:
        import polars as pl
    except ImportError as exc:
        raise SystemExit(
            "Polars is not installed. Run: pip install polars"
        ) from exc

    parser = argparse.ArgumentParser(description="Analyze free 1st-of-month samples with Polars.")
    parser.add_argument("--venue", default="hyperliquid_hip3", help="Target venue name.")
    parser.add_argument("--dataset", default="book_snapshots", help="Target normalized dataset.")
    parser.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"), help="Sample month (YYYY-MM).")
    parser.add_argument("--hour", default="00", help="UTC hour partition (00..23).")
    args = parser.parse_args()

    client = DataClient(api_key=None)
    paths = client.download_free_sample(args.venue, args.dataset, args.month, hours=[args.hour])
    if not paths:
        print(f"No free sample files found yet for {args.venue}/{args.dataset} on {args.month}-01 hr={args.hour}.")
        return

    lf = pl.scan_parquet([str(p) for p in paths])
    cols = lf.collect_schema().names()
    print(f"Loaded {len(paths)} Parquet file(s) | columns={cols}")

    if {"best_bid", "best_ask"}.issubset(cols):
        group_col = next((c for c in ("coin", "symbol", "market_slug", "asset_id") if c in cols), None)
        if group_col:
            summary = (
                lf.with_columns(((pl.col("best_ask") - pl.col("best_bid"))).alias("spread"))
                .group_by(group_col)
                .agg(
                    pl.len().alias("snapshots"),
                    pl.col("spread").median().alias("median_spread"),
                )
                .sort("snapshots", descending=True)
                .head(10)
                .collect()
            )
            print(summary)
            return

    print(lf.head(5).collect())


if __name__ == "__main__":
    main()
