"""Zero-egress Cloudflare R2 Gateway client with multi-venue helpers, caching & DuckDB utilities."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import httpx

from preddata import __version__

SUPPORTED_VENUES: tuple[str, ...] = (
    "polymarket",
    "polymarket_us",
    "kalshi",
    "hyperliquid",
    "hyperliquid_hip3",
    "hyperliquid_perps",
    "hyperliquid_spot",
    "popdex",
)

CROSS_VENUE_DATASET = "cross_venue"

HYPERLIQUID_VENUE_ALIASES: dict[str, str] = {
    "hip4": "hyperliquid",
    "outcomes": "hyperliquid",
    "hyperliquid": "hyperliquid",
    "hip3": "hyperliquid_hip3",
    "hyperliquid_hip3": "hyperliquid_hip3",
    "perps": "hyperliquid_perps",
    "main_perps": "hyperliquid_perps",
    "hyperliquid_perps": "hyperliquid_perps",
    "spot": "hyperliquid_spot",
    "hyperliquid_spot": "hyperliquid_spot",
}


def _validate_public_prefix(prefix: str) -> None:
    if not prefix or ".." in prefix:
        raise ValueError(f"Invalid catalog/object prefix: {prefix!r}")
    if not (prefix.startswith("normalized/") or prefix.startswith("historical/")):
        raise ValueError(
            f"Prefix must start with 'normalized/' or 'historical/' (got {prefix!r})."
        )


def _normalize_venue(venue: str, *, allow_cross_venue: bool = True) -> str:
    v = venue.strip().lower()
    if v in SUPPORTED_VENUES or (allow_cross_venue and v == CROSS_VENUE_DATASET):
        return v
    raise ValueError(
        f"Unsupported venue {venue!r}. Supported: {', '.join(SUPPORTED_VENUES)}"
        + (f", {CROSS_VENUE_DATASET}" if allow_cross_venue else "")
    )


def _normalize_sample_date(sample_month_or_date: str) -> str:
    s = sample_month_or_date.strip()
    if len(s) == 7 and s[4] == "-":
        return f"{s}-01"
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        if not s.endswith("-01"):
            raise ValueError(
                f"Free samples are published on the 1st UTC day of every month (YYYY-MM-01); got {s!r}."
            )
        return s
    raise ValueError(f"Expected 'YYYY-MM' or 'YYYY-MM-01', got {sample_month_or_date!r}.")


class DataClient:
    """
    Lightweight client for downloading Zstd Parquet partitions from the Edge API Gateway.

    Pass `api_key=None` to access zero-key free samples (1st UTC day of every month + series catalogs).
    """

    def __init__(
        self,
        *,
        base_url: str = "https://api.sardaukar.ai",
        api_key: str | None = None,
        cache_dir: str | Path = ".preddata_cache",
        timeout_sec: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout_sec = timeout_sec

    def _headers(self) -> dict[str, str]:
        headers = {"User-Agent": f"preddata-sdk/{__version__}"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def health(self) -> dict[str, Any]:
        """Fetch live `/v1/health` status and supported venue list from the Edge Gateway."""
        with httpx.Client(timeout=self.timeout_sec, headers=self._headers()) as client:
            resp = client.get(f"{self.base_url}/v1/health")
            resp.raise_for_status()
            return resp.json()

    def plans(self) -> dict[str, Any]:
        """Fetch live `/v1/plans` pricing tiers and lookback rules."""
        with httpx.Client(timeout=self.timeout_sec, headers=self._headers()) as client:
            resp = client.get(f"{self.base_url}/v1/plans")
            resp.raise_for_status()
            return resp.json()

    def me(self) -> dict[str, Any]:
        """Fetch entitlements and anchored lookback cutoff for the configured API key."""
        if not self.api_key:
            raise ValueError("API key required to call /v1/me.")
        with httpx.Client(timeout=self.timeout_sec, headers=self._headers()) as client:
            resp = client.get(f"{self.base_url}/v1/me")
            resp.raise_for_status()
            return resp.json()

    def list_catalog(self, prefix: str = "normalized/", limit: int = 500) -> list[dict[str, Any]]:
        """List available Parquet files under `normalized/` or `historical/`."""
        _validate_public_prefix(prefix)
        files: list[dict[str, Any]] = []
        cursor: str | None = None
        with httpx.Client(timeout=self.timeout_sec, headers=self._headers()) as client:
            while True:
                params: dict[str, Any] = {"prefix": prefix, "limit": limit}
                if cursor:
                    params["cursor"] = cursor
                resp = client.get(f"{self.base_url}/v1/catalog", params=params)
                resp.raise_for_status()
                payload = resp.json()
                files.extend(payload.get("files", []))
                if not payload.get("truncated") or not payload.get("cursor"):
                    break
                cursor = payload["cursor"]
        return files

    def download_key(self, object_key: str, *, force: bool = False) -> Path:
        """Download a single Parquet partition with local disk caching."""
        _validate_public_prefix(object_key)
        dest = self.cache_dir / object_key
        if dest.exists() and not force:
            return dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".parquet.part")

        with httpx.Client(timeout=self.timeout_sec, headers=self._headers()) as client:
            with client.stream("GET", f"{self.base_url}/v1/files/{object_key}") as resp:
                resp.raise_for_status()
                with tmp.open("wb") as fp:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        fp.write(chunk)
        tmp.replace(dest)
        return dest

    def download_day(
        self,
        venue: str,
        dataset: str,
        dt: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """Download all hourly normalized Parquet files for a UTC day (`YYYY-MM-DD`)."""
        norm_venue = _normalize_venue(venue)
        prefix = f"normalized/venue={norm_venue}/dataset={dataset}/dt={dt}/"
        entries = self.list_catalog(prefix=prefix)
        if hours is not None:
            allowed = {f"hr={h.zfill(2)}" for h in hours}
            entries = [e for e in entries if any(h in e["key"] for h in allowed)]
        return [self.download_key(e["key"], force=force) for e in entries]

    def download_free_sample(
        self,
        venue: str,
        dataset: str,
        sample_month: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """
        Download zero-key free sample Parquet files for the 1st UTC day of `sample_month`
        (`YYYY-MM` or `YYYY-MM-01`).

        An empty list means the catalog has no matching partitions. Check for
        files before replaying a book or querying Parquet.
        """
        dt = _normalize_sample_date(sample_month)
        return self.download_day(venue, dataset, dt, hours=hours, force=force)

    def download_hyperliquid_day(
        self,
        market_type: str,
        dataset: str,
        dt: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """
        Download hourly normalized Hyperliquid Parquet files for any of the 4 live venues:
          - `hip4` / `outcomes` / `hyperliquid`
          - `hip3` / `hyperliquid_hip3`
          - `perps` / `main_perps` / `hyperliquid_perps`
          - `spot` / `hyperliquid_spot`
        """
        alias = market_type.strip().lower()
        venue = HYPERLIQUID_VENUE_ALIASES.get(alias)
        if not venue:
            raise ValueError(
                f"Unknown Hyperliquid market_type {market_type!r}. "
                f"Expected one of: {', '.join(sorted(HYPERLIQUID_VENUE_ALIASES))}"
            )
        return self.download_day(venue, dataset, dt, hours=hours, force=force)

    def download_polymarket_us_day(
        self,
        dataset: str,
        dt: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """Download hourly normalized Polymarket US (CFTC) Parquet files."""
        return self.download_day("polymarket_us", dataset, dt, hours=hours, force=force)

    def download_kalshi_day(
        self,
        dataset: str,
        dt: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """Download hourly normalized Kalshi Parquet files."""
        return self.download_day("kalshi", dataset, dt, hours=hours, force=force)

    def download_popdex_day(
        self,
        dataset: str,
        dt: str,
        *,
        hours: list[str] | None = None,
        force: bool = False,
    ) -> list[Path]:
        """Download hourly normalized PopDEX Perpetuals Parquet files."""
        return self.download_day("popdex", dataset, dt, hours=hours, force=force)

    def download_historical(
        self,
        venue: str,
        dataset: str,
        *,
        max_files: int | None = None,
    ) -> list[Path]:
        """Download Day-1 historical Parquet partitions (subject to plan lookback & tier entitlements)."""
        norm_venue = _normalize_venue(venue, allow_cross_venue=False)
        prefix = f"historical/venue={norm_venue}/dataset={dataset}/"
        entries = self.list_catalog(prefix=prefix)
        if max_files is not None:
            entries = entries[:max_files]
        return [self.download_key(e["key"]) for e in entries]

    def download_historical_month(
        self,
        venue: str,
        dataset: str,
        ym: str,
        *,
        force: bool = False,
    ) -> list[Path]:
        """Download monthly (`ym=YYYY-MM`) historical Parquet partitions for a venue/dataset."""
        norm_venue = _normalize_venue(venue, allow_cross_venue=False)
        if len(ym) != 7 or ym[4] != "-":
            raise ValueError(f"Expected month string 'YYYY-MM', got {ym!r}.")
        prefix = f"historical/venue={norm_venue}/dataset={dataset}/ym={ym}/"
        entries = self.list_catalog(prefix=prefix)
        return [self.download_key(e["key"], force=force) for e in entries]

    def download_event_mapping(self, dt: str, *, force: bool = False) -> list[Path]:
        """Download canonical Polymarket <-> Kalshi cross-venue event mapping & rule-diff Parquet for a UTC day."""
        prefix = f"normalized/venue={CROSS_VENUE_DATASET}/dataset=event_mapping/dt={dt}/"
        entries = self.list_catalog(prefix=prefix)
        return [self.download_key(e["key"], force=force) for e in entries]

    def download_event_mapping_3way(self, dt: str, *, force: bool = False) -> list[Path]:
        """Download canonical 3-way Polymarket Global <-> Polymarket US <-> Kalshi event mapping & 7-flag basis Parquet for a UTC day."""
        prefix = f"normalized/venue={CROSS_VENUE_DATASET}/dataset=event_mapping_3way/dt={dt}/"
        entries = self.list_catalog(prefix=prefix)
        return [self.download_key(e["key"], force=force) for e in entries]

    @staticmethod
    def query_duckdb(paths: list[Path], sql_where: str = "", limit: int | None = None) -> list[tuple]:
        """Convenience DuckDB query helper over downloaded Parquet files."""
        if not paths:
            return []
        path_list = ", ".join(f"'{p.as_posix().replace(chr(39), chr(39)*2)}'" for p in paths)
        where_clause = f"WHERE {sql_where}" if sql_where else ""
        limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
        con = duckdb.connect()
        try:
            return con.execute(
                f"SELECT * FROM read_parquet([{path_list}]) {where_clause} {limit_clause}"
            ).fetchall()
        finally:
            con.close()
