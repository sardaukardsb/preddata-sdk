"""
Multi-venue deterministic L2 order-book replay example (`preddata-sdk`).

Demonstrates replaying free 1st-of-month samples (`dt=YYYY-MM-01`, no API key) across
Hyperliquid (HIP-4 / HIP-3 / Perps / Spot), Polymarket US, and PopDEX.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from preddata import (
    DataClient,
    HyperliquidBookReplayer,
    PolymarketUSBookReplayer,
    PopDEXBookReplayer,
)


def first_identifier(paths: list[Path], column: str) -> str | None:
    if not paths:
        return None
    with duckdb.connect() as con:
        row = con.execute(
            f"SELECT {column} FROM read_parquet(?) WHERE {column} <> '' LIMIT 1",
            [[str(path) for path in paths]],
        ).fetchone()
    return row[0] if row else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Multi-venue L2 replay on free 1st-of-month samples.")
    parser.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"), help="Sample month (YYYY-MM).")
    parser.add_argument("--hour", default="00", help="UTC hour (00..23).")
    args = parser.parse_args()

    client = DataClient(api_key=None)

    # 1. Hyperliquid HIP-3 (builder-deployed stocks / commodities / FX perps)
    hip3_paths = client.download_free_sample("hyperliquid_hip3", "book_snapshots", args.month, hours=[args.hour])
    coin = first_identifier(hip3_paths, "coin")
    if coin:
        print(f"Hyperliquid HIP-3 sample coin={coin}:")
        for idx, book in enumerate(
            HyperliquidBookReplayer(snapshots_paths=hip3_paths).replay(coin, sample_every_ms=60_000)
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask} imb5={book.imbalance(5)}")
            if idx >= 2:
                break

    # 2. Polymarket US (CFTC)
    pm_us_paths = client.download_free_sample("polymarket_us", "book_snapshots", args.month, hours=[args.hour])
    slug = first_identifier(pm_us_paths, "market_slug")
    if slug:
        print(f"Polymarket US sample slug={slug}:")
        for idx, book in enumerate(
            PolymarketUSBookReplayer(snapshots_paths=pm_us_paths).replay(slug, sample_every_ms=60_000)
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask}")
            if idx >= 2:
                break

    # 3. PopDEX Perpetuals (snapshots + deltas)
    pop_snaps = client.download_free_sample("popdex", "book_snapshots", args.month, hours=[args.hour])
    symbol = first_identifier(pop_snaps, "symbol")
    if symbol:
        pop_deltas = client.download_free_sample("popdex", "book_deltas", args.month, hours=[args.hour])
        print(f"PopDEX sample symbol={symbol}:")
        for idx, book in enumerate(
            PopDEXBookReplayer(snapshots_paths=pop_snaps, deltas_paths=pop_deltas).replay(
                symbol, sample_every_ms=60_000
            )
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask}")
            if idx >= 2:
                break
    if not any((coin, slug, symbol)):
        print("No matching books. Run python -m preddata.quickstart to check the free catalog.")


if __name__ == "__main__":
    main()
