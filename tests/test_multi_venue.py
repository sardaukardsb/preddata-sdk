"""Unit tests for preddata-sdk v0.2.0 multi-venue client helpers and L2 book replayers."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from preddata import (
    SUPPORTED_VENUES,
    DataClient,
    HyperliquidBookReplayer,
    KalshiBookReplayer,
    PolymarketUSBookReplayer,
    PopDEXBookReplayer,
    __version__,
)


def test_version_and_supported_venues() -> None:
    assert __version__ == "0.2.0"
    assert SUPPORTED_VENUES == (
        "polymarket",
        "polymarket_us",
        "kalshi",
        "hyperliquid",
        "hyperliquid_hip3",
        "hyperliquid_perps",
        "hyperliquid_spot",
        "popdex",
    )


def test_client_blocks_private_prefix_and_routes_multi_venue_helpers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = DataClient(api_key=None, cache_dir=tmp_path)

    with pytest.raises(ValueError, match="normalized/"):
        client.list_catalog("private/venue=internal/")
    with pytest.raises(ValueError, match="Invalid catalog/object prefix"):
        client.download_key("normalized/../private/venue=internal/part-000.parquet")
    with pytest.raises(ValueError, match="1st UTC day"):
        client.download_free_sample("polymarket", "book_snapshots", "2027-01-15")
    with pytest.raises(ValueError, match="Unsupported venue"):
        client.download_day("private_internal", "odds", "2027-01-01")

    captured_prefixes: list[str] = []

    def _fake_list(prefix: str = "normalized/", limit: int = 500) -> list[dict]:
        captured_prefixes.append(prefix)
        return []

    monkeypatch.setattr(client, "list_catalog", _fake_list)

    client.download_free_sample("polymarket", "book_snapshots", "2027-01")
    client.download_hyperliquid_day("hip4", "book_snapshots", "2027-01-01")
    client.download_hyperliquid_day("hip3", "book_snapshots", "2027-01-01")
    client.download_hyperliquid_day("perps", "trades", "2027-01-01")
    client.download_hyperliquid_day("spot", "book_snapshots", "2027-01-01")
    client.download_polymarket_us_day("book_snapshots", "2027-01-01")
    client.download_kalshi_day("book", "2027-01-01")
    client.download_popdex_day("book_deltas", "2027-01-01")
    client.download_historical_month("popdex", "candles_1m", "2026-08")
    client.download_event_mapping("2026-12-29")
    client.download_event_mapping_3way("2026-12-29")

    assert captured_prefixes == [
        "normalized/venue=polymarket/dataset=book_snapshots/dt=2027-01-01/",
        "normalized/venue=hyperliquid/dataset=book_snapshots/dt=2027-01-01/",
        "normalized/venue=hyperliquid_hip3/dataset=book_snapshots/dt=2027-01-01/",
        "normalized/venue=hyperliquid_perps/dataset=trades/dt=2027-01-01/",
        "normalized/venue=hyperliquid_spot/dataset=book_snapshots/dt=2027-01-01/",
        "normalized/venue=polymarket_us/dataset=book_snapshots/dt=2027-01-01/",
        "normalized/venue=kalshi/dataset=book/dt=2027-01-01/",
        "normalized/venue=popdex/dataset=book_deltas/dt=2027-01-01/",
        "historical/venue=popdex/dataset=candles_1m/ym=2026-08/",
        "normalized/venue=cross_venue/dataset=event_mapping/dt=2026-12-29/",
        "normalized/venue=cross_venue/dataset=event_mapping_3way/dt=2026-12-29/",
    ]


def test_download_event_mapping_3way_downloads_listed_keys_with_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = DataClient(api_key="sd_test_key", cache_dir=tmp_path)
    expected_key = "normalized/venue=cross_venue/dataset=event_mapping_3way/dt=2026-12-29/part-000.parquet"
    list_calls: list[str] = []
    download_calls: list[tuple[str, bool]] = []

    def _fake_list(prefix: str = "normalized/", limit: int = 500) -> list[dict]:
        list_calls.append(prefix)
        return [{"key": expected_key, "size_bytes": 28920, "free_sample": False}]

    def _fake_download(object_key: str, *, force: bool = False) -> Path:
        download_calls.append((object_key, force))
        out = tmp_path / object_key
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"PAR1testPAR1")
        return out

    monkeypatch.setattr(client, "list_catalog", _fake_list)
    monkeypatch.setattr(client, "download_key", _fake_download)

    paths = client.download_event_mapping_3way("2026-12-29", force=True)

    assert list_calls == ["normalized/venue=cross_venue/dataset=event_mapping_3way/dt=2026-12-29/"]
    assert download_calls == [(expected_key, True)]
    assert paths == [tmp_path / expected_key]


def test_hyperliquid_book_replayer(tmp_path: Path) -> None:
    p = tmp_path / "hl_snaps.parquet"
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1000, 1500, 2200],
                "local_ts_us": [1000_000, 1500_000, 2200_000],
                "dex": ["xyz", "xyz", "xyz"],
                "coin": ["xyz:NVDA", "xyz:NVDA", "xyz:NVDA"],
                "bids_json": [
                    '[{"px":"140.0","sz":"10","n":2}]',
                    '[{"px":"140.5","sz":"12","n":1}]',
                    '[{"px":"141.0","sz":"20","n":3}]',
                ],
                "asks_json": [
                    '[{"px":"140.2","sz":"5","n":1}]',
                    '[{"px":"140.7","sz":"6","n":1}]',
                    '[{"px":"141.2","sz":"10","n":1}]',
                ],
            }
        ),
        p,
    )
    states = [
        (s.exchange_ts_ms, s.best_bid, s.best_ask)
        for s in HyperliquidBookReplayer(snapshots_paths=[p]).replay(
            "xyz:NVDA", sample_every_ms=1000
        )
    ]
    assert states == [
        (1000, 140.0, 140.2),
        (2200, 141.0, 141.2),
    ]


def test_polymarket_us_book_replayer(tmp_path: Path) -> None:
    p = tmp_path / "pm_us.parquet"
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1000],
                "local_ts_us": [1000_000],
                "market_slug": ["fed-cut-2027"],
                "bids_json": ['[{"px":{"value":"0.61"},"qty":"50"}]'],
                "offers_json": ['[{"px":{"value":"0.64"},"qty":"25"}]'],
            }
        ),
        p,
    )
    states = list(PolymarketUSBookReplayer(snapshots_paths=[p]).replay("fed-cut-2027"))
    assert len(states) == 1
    assert states[0].best_bid == 0.61
    assert states[0].best_ask == 0.64
    assert round(states[0].imbalance(5) or 0, 4) == round((50 - 25) / 75, 4)


def test_popdex_book_replayer_merges_snapshots_and_deltas(tmp_path: Path) -> None:
    snaps = tmp_path / "pop_snaps.parquet"
    deltas = tmp_path / "pop_deltas.parquet"
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1000],
                "local_ts_us": [1000_000],
                "symbol": ["BTCUSDT"],
                "bids_json": ['[["100000","2"],["99990","5"]]'],
                "asks_json": ['[["100010","1"],["100020","4"]]'],
            }
        ),
        snaps,
    )
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1100, 1200],
                "local_ts_us": [1100_000, 1200_000],
                "symbol": ["BTCUSDT", "BTCUSDT"],
                "bids_delta_json": ['[["100000","0"]]', '[["99995","3"]]'],
                "asks_delta_json": ['[]', '[["100010","0"]]'],
            }
        ),
        deltas,
    )
    states = [
        (s.exchange_ts_ms, s.best_bid, s.best_ask)
        for s in PopDEXBookReplayer(snapshots_paths=[snaps], deltas_paths=[deltas]).replay("BTCUSDT")
    ]
    assert states == [
        (1000, 100000.0, 100010.0),
        (1100, 99990.0, 100010.0),
        (1200, 99995.0, 100020.0),
    ]


def test_kalshi_book_replayer_cents_and_dollars(tmp_path: Path) -> None:
    p = tmp_path / "kalshi_book.parquet"
    frames = [
        {
            "type": "orderbook_snapshot",
            "msg": {
                "market_ticker": "KXTEST-1",
                "yes": [[45, 10], [44, 5]],
                "no": [[52, 8]],  # NO bid @ 52c == YES ask @ 48c
            },
        },
        {
            "type": "orderbook_delta",
            "msg": {"market_ticker": "KXTEST-1", "side": "no", "price": 52, "delta": -8},
        },
        {
            "type": "orderbook_delta",
            "msg": {"market_ticker": "KXTEST-1", "side": "no", "price_dollars": "0.50", "delta": 4},
        },
    ]
    pq.write_table(
        pa.Table.from_pydict(
            {
                "exchange_ts_ms": [1000, 1100, 1200],
                "local_ts_us": [1000_000, 1100_000, 1200_000],
                "event_type": ["orderbook_snapshot", "orderbook_delta", "orderbook_delta"],
                "market_id": ["KXTEST-1", "KXTEST-1", "KXTEST-1"],
                "raw_json": [json.dumps(f) for f in frames],
            }
        ),
        p,
    )
    states = [
        (s.exchange_ts_ms, s.best_bid, s.best_ask)
        for s in KalshiBookReplayer(book_paths=[p]).replay("KXTEST-1")
    ]
    assert states == [
        (1000, 0.45, 0.48),
        (1100, 0.45, None),
        (1200, 0.45, 0.50),
    ]
