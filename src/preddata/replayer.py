"""
Deterministic client-side L2 Limit Order Book Replayers (Tardis-machine style).

Supports all Sardaukar Data live order-book venues locally on the customer's CPU:
  - Polymarket Global:      `PolymarketBookReplayer` (`book_snapshots` + `book_deltas`)
  - Polymarket US (CFTC):   `PolymarketUSBookReplayer` (`book_snapshots` w/ `offers_json`)
  - Hyperliquid (all 4):    `HyperliquidBookReplayer` (HIP-4, HIP-3, Main-Dex Perps, Spot)
  - PopDEX Perpetuals:      `PopDEXBookReplayer` (`book_snapshots` + `book_deltas`)
  - Kalshi (CFTC DCM):      `KalshiBookReplayer` (`book` w/ `orderbook_snapshot` + `orderbook_delta`)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

import duckdb


def _sql_path_list(paths: list[str | Path]) -> str:
    norm = [
        (Path(p).as_posix() if isinstance(p, Path) else p).replace("'", "''")
        for p in paths
    ]
    return ", ".join(f"'{p}'" for p in norm)


def _parse_level_entry(entry: Any) -> tuple[float, float] | None:
    """
    Parse one L2 level from any supported exchange JSON format:
      - Polymarket Global: {"price": "0.48", "size": "100"}
      - Polymarket US:     {"px": {"value": "0.48"}, "qty": "100"}
      - Hyperliquid (x4):  {"px": "0.48", "sz": "100", "n": 1}
      - PopDEX:            ["0.48", "100"]
    """
    if isinstance(entry, dict):
        if "price" in entry and "size" in entry:
            return float(entry["price"]), float(entry["size"])
        if "px" in entry and "sz" in entry:
            return float(entry["px"]), float(entry["sz"])
        if "px" in entry and "qty" in entry:
            px_raw = entry["px"]
            px = float(px_raw["value"]) if isinstance(px_raw, dict) else float(px_raw)
            return px, float(entry["qty"])
        return None
    if isinstance(entry, (list, tuple)) and len(entry) >= 2:
        return float(entry[0]), float(entry[1])
    return None


@dataclass
class OrderBookState:
    """In-memory L2 limit order book for one outcome token, coin, ticker, or symbol."""

    asset_id: str
    exchange_ts_ms: int = 0
    local_ts_us: int = 0
    bids: dict[float, float] = field(default_factory=dict)  # price -> size
    asks: dict[float, float] = field(default_factory=dict)  # price -> size
    update_count: int = 0

    def apply_snapshot(
        self,
        bids_json: str | None,
        asks_json: str | None,
        *,
        exchange_ts_ms: int,
        local_ts_us: int,
    ) -> None:
        self.bids.clear()
        self.asks.clear()
        if bids_json:
            for lvl in json.loads(bids_json):
                parsed = _parse_level_entry(lvl)
                if parsed is not None and parsed[1] > 0:
                    self.bids[parsed[0]] = parsed[1]
        if asks_json:
            for lvl in json.loads(asks_json):
                parsed = _parse_level_entry(lvl)
                if parsed is not None and parsed[1] > 0:
                    self.asks[parsed[0]] = parsed[1]
        self.exchange_ts_ms = exchange_ts_ms
        self.local_ts_us = local_ts_us
        self.update_count += 1

    def apply_delta(
        self,
        side: str,
        price: float,
        size: float,
        *,
        exchange_ts_ms: int,
        local_ts_us: int,
    ) -> None:
        book_side = self.bids if side.upper() in ("BUY", "BID") else self.asks
        if size <= 0.0:
            book_side.pop(price, None)
        else:
            book_side[price] = size
        self.exchange_ts_ms = exchange_ts_ms
        self.local_ts_us = local_ts_us
        self.update_count += 1

    def apply_level_deltas(
        self,
        bids_delta_json: str | None,
        asks_delta_json: str | None,
        *,
        exchange_ts_ms: int,
        local_ts_us: int,
    ) -> None:
        """Apply absolute-size level updates (`size <= 0` removes the level), e.g., PopDEX."""
        if bids_delta_json:
            for lvl in json.loads(bids_delta_json):
                parsed = _parse_level_entry(lvl)
                if parsed is None:
                    continue
                p, s = parsed
                if s <= 0.0:
                    self.bids.pop(p, None)
                else:
                    self.bids[p] = s
        if asks_delta_json:
            for lvl in json.loads(asks_delta_json):
                parsed = _parse_level_entry(lvl)
                if parsed is None:
                    continue
                p, s = parsed
                if s <= 0.0:
                    self.asks.pop(p, None)
                else:
                    self.asks[p] = s
        self.exchange_ts_ms = exchange_ts_ms
        self.local_ts_us = local_ts_us
        self.update_count += 1

    @property
    def best_bid(self) -> float | None:
        return max(self.bids.keys()) if self.bids else None

    @property
    def best_ask(self) -> float | None:
        return min(self.asks.keys()) if self.asks else None

    @property
    def mid(self) -> float | None:
        bb, ba = self.best_bid, self.best_ask
        if bb is None or ba is None:
            return None
        return (bb + ba) / 2.0

    @property
    def spread(self) -> float | None:
        bb, ba = self.best_bid, self.best_ask
        if bb is None or ba is None:
            return None
        return ba - bb

    def top_bids(self, levels: int = 5) -> list[tuple[float, float]]:
        return sorted(self.bids.items(), key=lambda x: x[0], reverse=True)[:levels]

    def top_asks(self, levels: int = 5) -> list[tuple[float, float]]:
        return sorted(self.asks.items(), key=lambda x: x[0])[:levels]

    def imbalance(self, levels: int = 5) -> float | None:
        """Top-N level order book imbalance in [-1, +1]: (bid_sz - ask_sz) / (bid_sz + ask_sz)."""
        bid_vol = sum(sz for _, sz in self.top_bids(levels))
        ask_vol = sum(sz for _, sz in self.top_asks(levels))
        tot = bid_vol + ask_vol
        if tot <= 0:
            return None
        return (bid_vol - ask_vol) / tot

    def vwap_for_notional(self, side: str, notional_usd: float) -> float | None:
        """
        Compute exact execution VWAP to buy or sell `notional_usd` walking the live L2 book.
        Returns None if book lacks sufficient depth.
        """
        if notional_usd <= 0:
            return None
        levels = self.top_asks(1000) if side.upper() == "BUY" else self.top_bids(1000)
        rem_usd = notional_usd
        total_shares = 0.0
        for price, size in levels:
            if price <= 0 or size <= 0:
                continue
            lvl_usd = price * size
            if lvl_usd >= rem_usd:
                total_shares += rem_usd / price
                rem_usd = 0.0
                break
            total_shares += size
            rem_usd -= lvl_usd
        if rem_usd > 1e-9 or total_shares <= 0:
            return None
        return notional_usd / total_shares


class PolymarketBookReplayer:
    """
    Streams deterministic L2 order-book states for an `asset_id` directly from
    normalized Polymarket Global `book_snapshots` and `book_deltas` Parquet files.
    """

    def __init__(
        self,
        *,
        snapshots_paths: list[str | Path],
        deltas_paths: list[str | Path],
        duckdb_connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        self.snapshots_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in snapshots_paths]
        self.deltas_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in deltas_paths]
        self._external_con = duckdb_connection

    def replay(
        self,
        asset_id: str,
        *,
        sample_every_ms: int | None = None,
    ) -> Iterator[OrderBookState]:
        """Yield live `OrderBookState` snapshots as each checkpoint/delta arrives."""
        con = self._external_con or duckdb.connect()
        owns_con = self._external_con is None
        try:
            snaps_list = _sql_path_list(self.snapshots_paths)
            deltas_list = _sql_path_list(self.deltas_paths)

            sql = f"""
            WITH snaps AS (
                SELECT
                    exchange_ts_ms,
                    local_ts_us,
                    0 AS kind_order,
                    'SNAPSHOT' AS kind,
                    NULL::VARCHAR AS side,
                    NULL::DOUBLE AS price,
                    NULL::DOUBLE AS size,
                    bids_json,
                    asks_json
                FROM read_parquet([{snaps_list}])
                WHERE asset_id = ?
            ),
            deltas AS (
                SELECT
                    exchange_ts_ms,
                    local_ts_us,
                    1 AS kind_order,
                    'DELTA' AS kind,
                    side,
                    price,
                    size,
                    NULL::VARCHAR AS bids_json,
                    NULL::VARCHAR AS asks_json
                FROM read_parquet([{deltas_list}])
                WHERE asset_id = ?
            )
            SELECT exchange_ts_ms, local_ts_us, kind, side, price, size, bids_json, asks_json
            FROM (SELECT * FROM snaps UNION ALL SELECT * FROM deltas)
            ORDER BY exchange_ts_ms ASC, local_ts_us ASC, kind_order ASC
            """
            cur = con.execute(sql, [asset_id, asset_id])
            book = OrderBookState(asset_id=asset_id)
            last_emitted_ms: int | None = None

            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                for ex_ts, loc_ts, kind, side, price, size, bids_json, asks_json in batch:
                    ex_ts_int = int(ex_ts or 0)
                    loc_ts_int = int(loc_ts or 0)
                    if kind == "SNAPSHOT":
                        book.apply_snapshot(
                            bids_json,
                            asks_json,
                            exchange_ts_ms=ex_ts_int,
                            local_ts_us=loc_ts_int,
                        )
                    else:
                        book.apply_delta(
                            str(side),
                            float(price),
                            float(size),
                            exchange_ts_ms=ex_ts_int,
                            local_ts_us=loc_ts_int,
                        )

                    if sample_every_ms is None:
                        yield book
                    elif last_emitted_ms is None or (ex_ts_int - last_emitted_ms) >= sample_every_ms:
                        last_emitted_ms = ex_ts_int
                        yield book
        finally:
            if owns_con:
                con.close()


class HyperliquidBookReplayer:
    """
    Streams deterministic 20-level L2 order-book states for all 4 Hyperliquid venues:
      `hyperliquid` (HIP-4), `hyperliquid_hip3`, `hyperliquid_perps`, and `hyperliquid_spot`.
    """

    def __init__(
        self,
        *,
        snapshots_paths: list[str | Path],
        duckdb_connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        self.snapshots_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in snapshots_paths]
        self._external_con = duckdb_connection

    def replay(
        self,
        coin: str,
        *,
        sample_every_ms: int | None = None,
    ) -> Iterator[OrderBookState]:
        """Yield `OrderBookState` for each 20-level `l2Book` snapshot of `coin`."""
        con = self._external_con or duckdb.connect()
        owns_con = self._external_con is None
        try:
            snaps_list = _sql_path_list(self.snapshots_paths)
            sql = f"""
            SELECT exchange_ts_ms, local_ts_us, bids_json, asks_json
            FROM read_parquet([{snaps_list}])
            WHERE coin = ?
            ORDER BY exchange_ts_ms ASC, local_ts_us ASC
            """
            cur = con.execute(sql, [coin])
            book = OrderBookState(asset_id=coin)
            last_emitted_ms: int | None = None

            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                for ex_ts, loc_ts, bids_json, asks_json in batch:
                    ex_ts_int = int(ex_ts or 0)
                    book.apply_snapshot(
                        bids_json,
                        asks_json,
                        exchange_ts_ms=ex_ts_int,
                        local_ts_us=int(loc_ts or 0),
                    )
                    if sample_every_ms is None:
                        yield book
                    elif last_emitted_ms is None or (ex_ts_int - last_emitted_ms) >= sample_every_ms:
                        last_emitted_ms = ex_ts_int
                        yield book
        finally:
            if owns_con:
                con.close()


class PolymarketUSBookReplayer:
    """
    Streams deterministic L2 order-book states for Polymarket US (CFTC) `book_snapshots`
    Parquet files (`bids_json` + `offers_json` keyed by `market_slug`).
    """

    def __init__(
        self,
        *,
        snapshots_paths: list[str | Path],
        duckdb_connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        self.snapshots_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in snapshots_paths]
        self._external_con = duckdb_connection

    def replay(
        self,
        market_slug: str,
        *,
        sample_every_ms: int | None = None,
    ) -> Iterator[OrderBookState]:
        con = self._external_con or duckdb.connect()
        owns_con = self._external_con is None
        try:
            snaps_list = _sql_path_list(self.snapshots_paths)
            sql = f"""
            SELECT exchange_ts_ms, local_ts_us, bids_json, offers_json
            FROM read_parquet([{snaps_list}])
            WHERE market_slug = ?
            ORDER BY exchange_ts_ms ASC, local_ts_us ASC
            """
            cur = con.execute(sql, [market_slug])
            book = OrderBookState(asset_id=market_slug)
            last_emitted_ms: int | None = None

            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                for ex_ts, loc_ts, bids_json, offers_json in batch:
                    ex_ts_int = int(ex_ts or 0)
                    book.apply_snapshot(
                        bids_json,
                        offers_json,
                        exchange_ts_ms=ex_ts_int,
                        local_ts_us=int(loc_ts or 0),
                    )
                    if sample_every_ms is None:
                        yield book
                    elif last_emitted_ms is None or (ex_ts_int - last_emitted_ms) >= sample_every_ms:
                        last_emitted_ms = ex_ts_int
                        yield book
        finally:
            if owns_con:
                con.close()


class PopDEXBookReplayer:
    """
    Streams deterministic L2 order-book states for PopDEX perpetuals by merging
    `book_snapshots` (`levels=200` REST + WS snapshots) with `book_deltas`.
    """

    def __init__(
        self,
        *,
        snapshots_paths: list[str | Path],
        deltas_paths: list[str | Path] | None = None,
        duckdb_connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        self.snapshots_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in snapshots_paths]
        self.deltas_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in (deltas_paths or [])]
        self._external_con = duckdb_connection

    def replay(
        self,
        symbol: str,
        *,
        sample_every_ms: int | None = None,
    ) -> Iterator[OrderBookState]:
        con = self._external_con or duckdb.connect()
        owns_con = self._external_con is None
        try:
            snaps_list = _sql_path_list(self.snapshots_paths)
            params: list[Any] = [symbol]
            if self.deltas_paths:
                deltas_list = _sql_path_list(self.deltas_paths)
                sql = f"""
                WITH snaps AS (
                    SELECT
                        exchange_ts_ms,
                        local_ts_us,
                        0 AS kind_order,
                        'SNAPSHOT' AS kind,
                        bids_json,
                        asks_json
                    FROM read_parquet([{snaps_list}])
                    WHERE symbol = ?
                ),
                deltas AS (
                    SELECT
                        exchange_ts_ms,
                        local_ts_us,
                        1 AS kind_order,
                        'DELTA' AS kind,
                        bids_delta_json AS bids_json,
                        asks_delta_json AS asks_json
                    FROM read_parquet([{deltas_list}])
                    WHERE symbol = ?
                )
                SELECT exchange_ts_ms, local_ts_us, kind, bids_json, asks_json
                FROM (SELECT * FROM snaps UNION ALL SELECT * FROM deltas)
                ORDER BY exchange_ts_ms ASC, local_ts_us ASC, kind_order ASC
                """
                params.append(symbol)
            else:
                sql = f"""
                SELECT exchange_ts_ms, local_ts_us, 'SNAPSHOT' AS kind, bids_json, asks_json
                FROM read_parquet([{snaps_list}])
                WHERE symbol = ?
                ORDER BY exchange_ts_ms ASC, local_ts_us ASC
                """

            cur = con.execute(sql, params)
            book = OrderBookState(asset_id=symbol)
            last_emitted_ms: int | None = None

            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                for ex_ts, loc_ts, kind, bids_json, asks_json in batch:
                    ex_ts_int = int(ex_ts or 0)
                    loc_ts_int = int(loc_ts or 0)
                    if kind == "SNAPSHOT":
                        book.apply_snapshot(
                            bids_json,
                            asks_json,
                            exchange_ts_ms=ex_ts_int,
                            local_ts_us=loc_ts_int,
                        )
                    else:
                        book.apply_level_deltas(
                            bids_json,
                            asks_json,
                            exchange_ts_ms=ex_ts_int,
                            local_ts_us=loc_ts_int,
                        )

                    if sample_every_ms is None:
                        yield book
                    elif last_emitted_ms is None or (ex_ts_int - last_emitted_ms) >= sample_every_ms:
                        last_emitted_ms = ex_ts_int
                        yield book
        finally:
            if owns_con:
                con.close()


class KalshiBookReplayer:
    """
    Streams deterministic YES-equivalent L2 order-book states from normalized
    Kalshi `dataset=book` Parquet files (`orderbook_snapshot` + `orderbook_delta`).

    In Kalshi's binary complement order book, a NO bid at price `p` is exposed as
    a YES ask at `1.0 - p`. Supports both legacy cent arrays (`yes`/`no`) and
    fixed-point dollar arrays (`yes_dollars`/`no_dollars`).
    """

    def __init__(
        self,
        *,
        book_paths: list[str | Path],
        duckdb_connection: duckdb.DuckDBPyConnection | None = None,
    ) -> None:
        self.book_paths = [Path(p).as_posix() if isinstance(p, Path) else p for p in book_paths]
        self._external_con = duckdb_connection

    @staticmethod
    def _to_dollar_price(raw_price: Any, *, is_dollars: bool) -> float:
        p = float(raw_price)
        return round(p if is_dollars else p / 100.0, 6)

    @staticmethod
    def _sync_yes_view(
        book: OrderBookState,
        yes_bids: dict[float, float],
        no_bids: dict[float, float],
    ) -> None:
        book.bids.clear()
        book.asks.clear()
        for p, q in yes_bids.items():
            if q > 0:
                book.bids[p] = q
        for p, q in no_bids.items():
            if q > 0:
                book.asks[round(1.0 - p, 6)] = q

    def replay(
        self,
        market_ticker: str,
        *,
        sample_every_ms: int | None = None,
    ) -> Iterator[OrderBookState]:
        con = self._external_con or duckdb.connect()
        owns_con = self._external_con is None
        try:
            paths_list = _sql_path_list(self.book_paths)
            sql = f"""
            SELECT exchange_ts_ms, local_ts_us, event_type, raw_json
            FROM read_parquet([{paths_list}])
            WHERE market_id = ?
            ORDER BY exchange_ts_ms ASC, local_ts_us ASC
            """
            cur = con.execute(sql, [market_ticker])
            book = OrderBookState(asset_id=market_ticker)
            yes_bids: dict[float, float] = {}
            no_bids: dict[float, float] = {}
            last_emitted_ms: int | None = None

            while True:
                batch = cur.fetchmany(10_000)
                if not batch:
                    break
                for ex_ts, loc_ts, event_type, raw_json in batch:
                    if not raw_json:
                        continue
                    try:
                        obj = json.loads(raw_json)
                    except json.JSONDecodeError:
                        continue
                    msg = obj.get("msg") if isinstance(obj.get("msg"), dict) else {}
                    ev = str(event_type or obj.get("type") or "").lower()
                    ex_ts_int = int(ex_ts or 0)
                    loc_ts_int = int(loc_ts or 0)

                    if ev == "orderbook_snapshot":
                        yes_bids.clear()
                        no_bids.clear()
                        if "yes_dollars" in msg or "no_dollars" in msg:
                            for lvl in msg.get("yes_dollars") or []:
                                if isinstance(lvl, list) and len(lvl) >= 2 and float(lvl[1]) > 0:
                                    yes_bids[self._to_dollar_price(lvl[0], is_dollars=True)] = float(lvl[1])
                            for lvl in msg.get("no_dollars") or []:
                                if isinstance(lvl, list) and len(lvl) >= 2 and float(lvl[1]) > 0:
                                    no_bids[self._to_dollar_price(lvl[0], is_dollars=True)] = float(lvl[1])
                        else:
                            for lvl in msg.get("yes") or []:
                                if isinstance(lvl, list) and len(lvl) >= 2 and float(lvl[1]) > 0:
                                    yes_bids[self._to_dollar_price(lvl[0], is_dollars=False)] = float(lvl[1])
                            for lvl in msg.get("no") or []:
                                if isinstance(lvl, list) and len(lvl) >= 2 and float(lvl[1]) > 0:
                                    no_bids[self._to_dollar_price(lvl[0], is_dollars=False)] = float(lvl[1])
                        self._sync_yes_view(book, yes_bids, no_bids)
                        book.exchange_ts_ms = ex_ts_int
                        book.local_ts_us = loc_ts_int
                        book.update_count += 1
                    elif ev == "orderbook_delta":
                        side = str(msg.get("side") or "").lower()
                        if side not in ("yes", "no"):
                            continue
                        if "price_dollars" in msg:
                            price = self._to_dollar_price(msg["price_dollars"], is_dollars=True)
                        elif "price" in msg:
                            price = self._to_dollar_price(msg["price"], is_dollars=False)
                        else:
                            continue
                        delta = float(msg.get("delta", 0.0))
                        target = yes_bids if side == "yes" else no_bids
                        new_qty = target.get(price, 0.0) + delta
                        if new_qty <= 1e-12:
                            target.pop(price, None)
                        else:
                            target[price] = new_qty
                        self._sync_yes_view(book, yes_bids, no_bids)
                        book.exchange_ts_ms = ex_ts_int
                        book.local_ts_us = loc_ts_int
                        book.update_count += 1
                    else:
                        continue

                    if sample_every_ms is None:
                        yield book
                    elif last_emitted_ms is None or (ex_ts_int - last_emitted_ms) >= sample_every_ms:
                        last_emitted_ms = ex_ts_int
                        yield book
        finally:
            if owns_con:
                con.close()
