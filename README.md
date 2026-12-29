# preddata-sdk (`0.2.0`)

Official open-source Python SDK and deterministic client-side L2 order-book replayers for **[Sardaukar Data](https://sardaukar.ai)** (`api.sardaukar.ai`).

Read the full **[DuckDB & Polars Quickstart Guide](https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** to query a free keyless Parquet sample in 30 seconds.

## Supported Live Venues (7 Unrestricted Venues)
- **Polymarket Global** (`polymarket`) — `PolymarketBookReplayer` (`book_snapshots` + `book_deltas`)
- **Polymarket US (CFTC)** (`polymarket_us`) — `PolymarketUSBookReplayer` (`book_snapshots`)
- **Hyperliquid HIP-4 Outcomes** (`hyperliquid`) — `HyperliquidBookReplayer` (`book_snapshots`)
- **Hyperliquid HIP-3 Builder Perps** (`hyperliquid_hip3`) — `HyperliquidBookReplayer` (`book_snapshots`)
- **Hyperliquid Main-Dex Perps** (`hyperliquid_perps`) — `HyperliquidBookReplayer` (`book_snapshots`)
- **Hyperliquid Spot** (`hyperliquid_spot`) — `HyperliquidBookReplayer` (`book_snapshots`)
- **PopDEX Perpetuals** (`popdex`) — `PopDEXBookReplayer` (`book_snapshots` + `book_deltas`)

## Features
- **Zero-Key Free Samples:** Download the keyless Polymarket US series catalog (`historical/venue=polymarket_us/dataset=series/part-0000.parquet`) and normalized 1st-of-month files (`dt=YYYY-MM-01`) with `api_key=None`.
- **Zero-Server-Compute L2 Replay:** Stream Zstd Parquet locally and reconstruct exact tick-by-tick order books, top-N imbalance, spreads, and notional execution VWAP on your own CPU across all 7 live venues.
- **DuckDB / Polars / PyArrow Native:** Local file caching with Hive-partitioned paths + ready-to-run starter scripts in `examples/`.

## Installation

```bash
pip install preddata-sdk
# Optional Polars helper extra:
pip install "preddata-sdk[polars]"
```

## Quickstart (No API Key Required)

See the [Sardaukar Data Quickstart](https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk) for full catalog inspection and DuckDB/Polars examples.

```python
from preddata import DataClient, HyperliquidBookReplayer, PolymarketBookReplayer

client = DataClient(api_key=None)  # No API key needed for free samples

# Immediate reader test: 300 Polymarket US series records (metadata only)
series_files = client.download_historical("polymarket_us", "series", max_files=1)
print(client.query_duckdb(series_files, limit=5))

# First-of-month normalized tick & L2 book samples (dt=YYYY-MM-01)
snaps  = client.download_free_sample("polymarket", "book_snapshots", "2027-01")
deltas = client.download_free_sample("polymarket", "book_deltas",    "2027-01")
for book in PolymarketBookReplayer(snapshots_paths=snaps, deltas_paths=deltas).replay(
    asset_id="217426...", sample_every_ms=1000
):
    print(book.exchange_ts_ms, book.best_bid, book.best_ask, book.vwap_for_notional("BUY", 5_000))

# Hyperliquid HIP-3 / HIP-4 / Main-Dex Perps / Spot
hip3_snaps = client.download_hyperliquid_day("hip3", "book_snapshots", "2027-01-01", hours=["00"])
for book in HyperliquidBookReplayer(snapshots_paths=hip3_snaps).replay("xyz:NVDA", sample_every_ms=1000):
    print(book.exchange_ts_ms, book.best_bid, book.best_ask, book.imbalance(5))
```

## Starter Scripts (`examples/`)
- `examples/quickstart_duckdb_free_sample.py` — Zero-key DuckDB summary across all 7 unrestricted live venues
- `examples/quickstart_polars_free_sample.py` — Zero-key Polars lazy scan & spread analysis
- `examples/quickstart_multi_venue_replay.py` — Deterministic L2 replay across Hyperliquid, Polymarket US, and PopDEX

## Documentation & License

- Quickstart & Free Samples: [https://sardaukar.ai/docs/quickstart/](https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- License: MIT — see [LICENSE](LICENSE).
