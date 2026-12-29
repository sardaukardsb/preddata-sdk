"""
Multi-venue deterministic L2 order-book replay example (`preddata-sdk` v0.2.0).

Demonstrates replaying free 1st-of-month samples (`dt=YYYY-MM-01`, no API key) across
Hyperliquid (HIP-4 / HIP-3 / Perps / Spot), Polymarket US, and PopDEX.
"""

from __future__ import annotations

import argparse

from preddata import (
    DataClient,
    HyperliquidBookReplayer,
    PolymarketUSBookReplayer,
    PopDEXBookReplayer,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Multi-venue L2 replay on free 1st-of-month samples.")
    parser.add_argument("--month", default="2027-01", help="Sample month (YYYY-MM).")
    parser.add_argument("--hour", default="00", help="UTC hour (00..23).")
    args = parser.parse_args()

    client = DataClient(api_key=None)

    # 1. Hyperliquid HIP-3 (builder-deployed stocks / commodities / FX perps)
    hip3_paths = client.download_hyperliquid_day("hip3", "book_snapshots", f"{args.month}-01", hours=[args.hour])
    if hip3_paths:
        coin = client.query_duckdb(hip3_paths, limit=1)[0][3]
        print(f"Hyperliquid HIP-3 sample coin={coin}:")
        for idx, book in enumerate(
            HyperliquidBookReplayer(snapshots_paths=hip3_paths).replay(coin, sample_every_ms=60_000)
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask} imb5={book.imbalance(5)}")
            if idx >= 2:
                break

    # 2. Polymarket US (CFTC)
    pm_us_paths = client.download_polymarket_us_day("book_snapshots", f"{args.month}-01", hours=[args.hour])
    if pm_us_paths:
        slug = client.query_duckdb(pm_us_paths, limit=1)[0][2]
        print(f"Polymarket US sample slug={slug}:")
        for idx, book in enumerate(
            PolymarketUSBookReplayer(snapshots_paths=pm_us_paths).replay(slug, sample_every_ms=60_000)
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask}")
            if idx >= 2:
                break

    # 3. PopDEX Perpetuals (snapshots + deltas)
    pop_snaps = client.download_popdex_day("book_snapshots", f"{args.month}-01", hours=[args.hour])
    pop_deltas = client.download_popdex_day("book_deltas", f"{args.month}-01", hours=[args.hour])
    if pop_snaps:
        symbol = client.query_duckdb(pop_snaps, limit=1)[0][2]
        print(f"PopDEX sample symbol={symbol}:")
        for idx, book in enumerate(
            PopDEXBookReplayer(snapshots_paths=pop_snaps, deltas_paths=pop_deltas).replay(
                symbol, sample_every_ms=60_000
            )
        ):
            print(f"  ts={book.exchange_ts_ms} bid={book.best_bid} ask={book.best_ask}")
            if idx >= 2:
                break


if __name__ == "__main__":
    main()
