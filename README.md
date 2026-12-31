# preddata-sdk (PyPI 0.2.1)

Official open-source Python SDK and deterministic client-side L2 order-book replayers for **[Sardaukar Data](https://sardaukar.ai/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** (`api.sardaukar.ai`).

Start with our **[DuckDB & Polars Quickstart Guide](https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** to query a free keyless Parquet sample in 30 seconds, explore the **[Python L2 Order Book Replay Guide](https://sardaukar.ai/docs/orderbook-replay/?utm_source=github&utm_medium=referral&utm_campaign=sdk)**, or copy runnable queries from our **[DuckDB Parquet SQL Recipes](https://sardaukar.ai/docs/duckdb-parquet-recipes/?utm_source=github&utm_medium=referral&utm_campaign=sdk)**.

## Quickstart without an API key

Use [preddata-sdk 0.2.1 from PyPI](https://pypi.org/project/preddata-sdk/0.2.1/) in a fresh Python 3.10+ environment. Run these commands outside the source checkout so Python loads the installed package.

```bash
python -m pip install --upgrade preddata-sdk==0.2.1
python -m preddata.quickstart
```

The command looks for the smallest free Polymarket trades file from the first day of the current month (UTC). It prints the filename, size and row count. If no trades file is listed, it reports that and shows a separate count for [Polymarket US series metadata](https://api.sardaukar.ai/v1/files/historical/venue=polymarket_us/dataset=series/part-0000.parquet). Series metadata describes markets and contains no trades.

To check a specific month, pass `--month YYYY-MM`. Add `--all-venues` for one file per venue. Add `--require-all` to download fresh files and exit with an error if any requested sample is missing. This mode never counts metadata as a sample. Use `--hour 00` to request only the first UTC hour.

### Read the series catalog from Python

This small download works independently of the monthly publication schedule.

```python
from preddata import DataClient

client = DataClient(api_key=None)
series = client.download_historical("polymarket_us", "series", max_files=1)
if series:
    print(client.query_duckdb(series, limit=5))
else:
    print("No series file is listed.")
```

### Replay one hour of Polymarket US order books

This optional example uses an actual market from the downloaded snapshots. The file can be tens of megabytes. An empty list means the requested hour is unavailable.

```python
from datetime import datetime, timezone

import duckdb
from preddata import DataClient, PolymarketUSBookReplayer

client = DataClient(api_key=None)
month = datetime.now(timezone.utc).strftime("%Y-%m")
files = client.download_free_sample("polymarket_us", "book_snapshots", month, hours=["00"])
if not files:
    print(f"No book snapshots listed for {month}-01 at 00 UTC.")
else:
    with duckdb.connect() as con:
        market = con.execute(
            "SELECT market_slug FROM read_parquet(?) WHERE market_slug <> '' LIMIT 1",
            [[str(path) for path in files]],
        ).fetchone()
    if market:
        replay = PolymarketUSBookReplayer(snapshots_paths=files)
        book = next(replay.replay(market[0]))
        print(market[0], book.exchange_ts_ms, book.best_bid, book.best_ask)
    else:
        print("No market in the selected hour.")
```

For Polars, install `python -m pip install "preddata-sdk[polars]==0.2.1"`. See the [order book replay guide](https://sardaukar.ai/docs/orderbook-replay/?utm_source=github&utm_medium=referral&utm_campaign=sdk) for other venues and [DuckDB recipes](https://sardaukar.ai/docs/duckdb-parquet-recipes/?utm_source=github&utm_medium=referral&utm_campaign=sdk) for additional queries.

## Supported Live Venues (All 8 Live Venues + Cross-Venue Mapping)

| Venue / Dataset | Venue Key | Replayer / Schema | Dataset Guide & Catalog |
|---|---|---|---|
| **Polymarket Global** | `polymarket` | `PolymarketBookReplayer` (`book_snapshots` + `book_deltas`, wallet-tagged `historical/trades`) | [Polymarket Tick Data & Order Books](https://sardaukar.ai/datasets/polymarket-tick-data/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Polymarket US (CFTC)** | `polymarket_us` | `PolymarketUSBookReplayer` (`book_snapshots`, live `trades`, CFTC `settlements`) | [Polymarket US Trades, L2 Books & Settlements](https://sardaukar.ai/datasets/polymarket-us/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Kalshi (CFTC DCM)** | `kalshi` | `KalshiBookReplayer` (`book` binary-complement YES/NO, `trades`, `ticker`, 196.13 GiB Day-1 archive) | [Kalshi Tick Data, L2 Order Books & Trades](https://sardaukar.ai/datasets/kalshi/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Hyperliquid HIP-4 Outcomes** | `hyperliquid` | `HyperliquidBookReplayer` (`book_snapshots`, dual-wallet `trades`, `settled_outcomes`) | [Hyperliquid HIP-4 Outcome Market Data](https://sardaukar.ai/datasets/hyperliquid-hip4/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Hyperliquid HIP-3 Builder Perps** | `hyperliquid_hip3` | `HyperliquidBookReplayer` (`book_snapshots`, 1s `asset_ctxs`, `funding_history`) | [Hyperliquid HIP-3 Builder Perps Data](https://sardaukar.ai/datasets/hyperliquid-hip3/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Hyperliquid Main-Dex Perps** | `hyperliquid_perps` | `HyperliquidBookReplayer` (`book_snapshots`, 1s `asset_ctxs`, Day-1 `funding_history`) | [Hyperliquid Perps Funding & Order Book Data](https://sardaukar.ai/datasets/hyperliquid-perps/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Hyperliquid Spot** | `hyperliquid_spot` | `HyperliquidBookReplayer` (`book_snapshots`, `pair_symbol` `trades`, `asset_ctxs`) | [Hyperliquid Spot Trades & Order Book Data](https://sardaukar.ai/datasets/hyperliquid-spot/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **PopDEX Perpetuals** | `popdex` | `PopDEXBookReplayer` (`book_snapshots` 200-level + block-stamped `book_deltas`, `candles_1m`) | [PopDEX Perpetuals L2 Order Book Data](https://sardaukar.ai/datasets/popdex/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |
| **Cross-Venue Event Mapping** | `cross_venue` | `DataClient.download_event_mapping` (2-way) & `DataClient.download_event_mapping_3way` (3-way + 7 basis flags) | [Cross-Venue Event Mapping & Rule-Diff Dataset](https://sardaukar.ai/datasets/cross-venue-event-mapping/?utm_source=github&utm_medium=referral&utm_campaign=sdk) |

## Features
- **Zero-Key Free Samples:** Download the keyless Polymarket US series catalog (`historical/venue=polymarket_us/dataset=series/part-0000.parquet`) and normalized 1st-of-month files (`dt=YYYY-MM-01`) with `api_key=None`.
- **Zero-Server-Compute L2 Replay:** Stream Zstd Parquet locally and reconstruct exact tick-by-tick order books, top-N imbalance, spreads, and notional execution VWAP on your own CPU across all 8 live venues (including Kalshi's binary complement book via `KalshiBookReplayer`).
- **Cross-Venue Event Mapping & Basis Signals:** Pull daily 2-way (`Polymarket Global <-> Kalshi`) and 3-way (`Polymarket Global <-> Polymarket US <-> Kalshi`) canonical event mappings with automated 7-flag settlement-rule diff signals.
- **DuckDB / Polars / PyArrow Native:** Local file caching with Hive-partitioned paths + ready-to-run starter scripts in `examples/`.

## Empirical Microstructure Research

Reproducible DuckDB studies queried directly from Sardaukar Data's Cloudflare R2 Zstd Parquet archive ([browse all studies](https://sardaukar.ai/research/?utm_source=github&utm_medium=referral&utm_campaign=sdk)):

- **[Hyperliquid HIP-4 Wallet Concentration & Spread Barbell](https://sardaukar.ai/research/hip4-wallet-concentration/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** — 710,841 fills across 1,167 wallets (Top 10 = 63.92% of two-sided flow), 1.87¢ median vs. 99.94¢ p90 spread barbell, and pre-settlement capture.
- **[Hyperliquid HIP-3 Weekend Dislocation & 1s Funding](https://sardaukar.ai/research/hip3-weekend-basis/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** — $4.63B parked weekend OI (-1.1%), -87.5% volume drop, 2.0x–3.6x mark-oracle basis widening, and 1-second funding spikes up to +122.47% ann.
- **[Polymarket Nov 2024 Wallet Concentration & Fill Regimes](https://sardaukar.ai/research/polymarket-election-wallet-concentration/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** — 567,930 fills across 89,474 wallets ($267.97M 12-market slice), Top 1% = 76.81% share, and 6.7x NBA vs. Election fill regimes.
- **[Kalshi Order Book Liquidity, Binary Skew & 196.13 GiB Archive](https://sardaukar.ai/research/kalshi-orderbook-liquidity/?utm_source=github&utm_medium=referral&utm_campaign=sdk)** — 18.72M deduplicated 24h fills ($783.04M taker cash), 741.3:1 L2 delta storm, 7.0¢ median spread, and 179.5x Day-1 archive expansion.

## API Keys, History Windows & Desk Pilots

Local L2 order-book replay (`PolymarketBookReplayer`, `PolymarketUSBookReplayer`, `KalshiBookReplayer`, `HyperliquidBookReplayer`, `PopDEXBookReplayer`), Polymarket US series metadata, and 1st-of-month normalized partitions (`dt=YYYY-MM-01`) require no API key. Paid keys unlock trailing and Day-1 history on [sardaukar.ai/#pricing](https://sardaukar.ai/?utm_source=github&utm_medium=referral&utm_campaign=sdk#pricing):

| Plan | Monthly Rate | Billing & History Depth | Key Allowances |
|---|---:|---|---|
| **Academic (`.edu`)** | `$350/mo` | Quarterly `365d` · Annual `2y` | Core datasets · single IP |
| **Solo** | `$650/mo` | Monthly `120d` · Quarterly `365d` · Annual `2y` | Core datasets · single IP |
| **Pro** | `$1,500/mo` | Monthly `120d` · Quarterly `365d` · Annual `3y` (incl. Nov 2024 election) | Adds wallet-tagged Polymarket fills + hourly 2-way/3-way `event_mapping` · single IP |
| **Fund / Desk** | `$4,500/mo` | Monthly `120d` · Quarterly `365d` · Annual **Full Day-1 (`2020/2021+`)** | All datasets · up to 10 multi-IP keys · bulk R2 sync · invoice/wire & 30-day pilot |

Self-serve Stripe Checkout and 30-day desk pilot / invoice requests are available on [sardaukar.ai/#pricing](https://sardaukar.ai/?utm_source=github&utm_medium=referral&utm_campaign=sdk#pricing).

## Test the source checkout

Use a separate virtual environment for development. An editable install replaces the PyPI package in that environment.

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

## Starter Scripts (`examples/`)
- `examples/quickstart_jan1_all_venues.py` — Checks all eight venues for a given month (`--month YYYY-MM`) and falls back to Polymarket US series metadata if no samples are listed.
- `examples/quickstart_duckdb_free_sample.py` — Zero-key DuckDB summary over free 1st-of-month samples
- `examples/quickstart_polars_free_sample.py` — Zero-key Polars lazy scan & spread analysis
- `examples/quickstart_multi_venue_replay.py` — Deterministic L2 replay across Hyperliquid, Polymarket US, and PopDEX

## Documentation & License

- Pricing, Plans & 30-Day Desk Pilots: [https://sardaukar.ai/#pricing](https://sardaukar.ai/?utm_source=github&utm_medium=referral&utm_campaign=sdk#pricing)
- Quickstart & Free Samples: [https://sardaukar.ai/docs/quickstart/](https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- Python L2 Order Book Replay Guide: [https://sardaukar.ai/docs/orderbook-replay/](https://sardaukar.ai/docs/orderbook-replay/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- DuckDB Parquet SQL Recipes: [https://sardaukar.ai/docs/duckdb-parquet-recipes/](https://sardaukar.ai/docs/duckdb-parquet-recipes/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- Cross-Venue Event Mapping: [https://sardaukar.ai/datasets/cross-venue-event-mapping/](https://sardaukar.ai/datasets/cross-venue-event-mapping/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- Empirical Research Hub: [https://sardaukar.ai/research/](https://sardaukar.ai/research/?utm_source=github&utm_medium=referral&utm_campaign=sdk)
- License: MIT — see [LICENSE](LICENSE).
