"""Unit tests for deterministic L2 order-book reconstruction & VWAP market impact."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from preddata.replayer import OrderBookState, PolymarketBookReplayer


def test_orderbook_state_microstructure_metrics() -> None:
    book = OrderBookState(asset_id="tok1")
    book.apply_snapshot(
        bids_json='[{"price":"0.48","size":"100"},{"price":"0.47","size":"200"}]',
        asks_json='[{"price":"0.52","size":"50"},{"price":"0.54","size":"100"}]',
        exchange_ts_ms=1000,
        local_ts_us=1000_000,
    )
    assert book.best_bid == 0.48
    assert book.best_ask == 0.52
    assert round(book.mid or 0, 4) == 0.50
    assert round(book.spread or 0, 4) == 0.04
    # bid_vol = 300, ask_vol = 150 -> imbalance = +150 / 450 = +0.3333
    assert round(book.imbalance(levels=5) or 0, 4) == 0.3333

    # Buying $26 fits completely on best ask (50 shares @ $0.52 = $26.00)
    assert round(book.vwap_for_notional("BUY", 26.0) or 0, 4) == 0.52

    # Delta clears 0.52 ask -> best ask moves to 0.54
    book.apply_delta("SELL", 0.52, 0.0, exchange_ts_ms=1050, local_ts_us=1050_000)
    assert book.best_ask == 0.54


def test_polymarket_replayer_from_parquet(tmp_path: Path) -> None:
    snaps_path = tmp_path / "snaps.parquet"
    deltas_path = tmp_path / "deltas.parquet"

    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1000],
                "local_ts_us": [1000_000],
                "market_id": ["0xm1"],
                "asset_id": ["tok1"],
                "book_hash": ["h1"],
                "bids_json": ['[{"price":"0.40","size":"100"}]'],
                "asks_json": ['[{"price":"0.60","size":"100"}]'],
            }
        ),
        snaps_path,
    )
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1100, 1200],
                "local_ts_us": [1100_000, 1200_000],
                "market_id": ["0xm1", "0xm1"],
                "asset_id": ["tok1", "tok1"],
                "side": ["BUY", "SELL"],
                "price": [0.45, 0.55],
                "size": [250.0, 200.0],
                "best_bid": [0.45, 0.45],
                "best_ask": [0.60, 0.55],
                "book_hash": ["h2", "h3"],
            }
        ),
        deltas_path,
    )

    replayer = PolymarketBookReplayer(snapshots_paths=[snaps_path], deltas_paths=[deltas_path])
    states = [(s.exchange_ts_ms, s.best_bid, s.best_ask) for s in replayer.replay("tok1")]
    assert states == [
        (1000, 0.40, 0.60),
        (1100, 0.45, 0.60),
        (1200, 0.45, 0.55),
    ]
