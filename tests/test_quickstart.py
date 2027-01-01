"""Run the public quickstart against temporary Parquet files without network access."""

from pathlib import Path
import re

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from preddata import DataClient, __version__, quickstart


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    series = tmp_path / "series.parquet"
    pq.write_table(pa.table({"slug": ["example-series"]}), series)
    entries = {}
    calls = []

    def listing(self, prefix, limit=500):
        assert self._headers() == {"User-Agent": f"preddata-sdk/{__version__}"}
        if prefix == "historical/venue=polymarket_us/dataset=series/":
            return [{"key": prefix + "series.parquet"}]
        return [row for row in entries.values() if row["key"].startswith(prefix)]

    def download(self, key, *, force=False):
        assert self.api_key is None
        calls.append((key, force))
        if key.endswith("/series.parquet"):
            return series
        assert entries[key]["free_sample"] is True
        return entries[key]["path"]

    monkeypatch.setattr(DataClient, "list_catalog", listing)
    monkeypatch.setattr(DataClient, "download_key", download)
    return entries, calls


def add_file(entries, path, venue, dataset, day="2027-01-01", hour="00", free=True):
    key = f"normalized/venue={venue}/dataset={dataset}/dt={day}/hr={hour}/part-000.parquet"
    entries[key] = {"key": key, "size_bytes": path.stat().st_size, "free_sample": free, "path": path}
    return key


def test_metadata_is_never_counted_as_a_monthly_sample(catalog, capsys):
    entries, calls = catalog
    add_file(entries, Path("series.parquet"), "polymarket", "trades", free=False)
    quickstart.main(["--month", "2027-01"])
    output = capsys.readouterr().out
    assert "0/1" in output and "series metadata | 1 rows" in output
    assert len(calls) == 1 and calls[0][0].startswith("historical/")
    calls.clear()
    with pytest.raises(SystemExit, match="Missing required"):
        quickstart.main(["--month", "2027-01", "--all-venues", "--require-all"])
    assert calls == []


def test_strict_check_requires_all_eight_and_forces_downloads(catalog, capsys):
    entries, calls = catalog
    keys = [add_file(entries, Path("series.parquet"), *target) for target in quickstart.TARGETS]
    args = ["--month", "2027-01-01", "--hour", "00", "--all-venues", "--require-all"]
    quickstart.main(args)
    assert "8/8" in capsys.readouterr().out
    assert calls == [(key, True) for key in keys]
    del entries[keys[-1]]
    with pytest.raises(SystemExit, match="Missing required"):
        quickstart.main(args)
    assert "7/8" in capsys.readouterr().out


def test_smallest_free_download_and_size_check(catalog):
    entries, calls = catalog
    path = Path("series.parquet")
    big = add_file(entries, path, "polymarket", "trades")
    entries[big]["size_bytes"] += 1
    small = add_file(entries, path, "polymarket", "trades", hour="01")
    quickstart.main(["--month", "2027-01"])
    assert calls == [(small, False)]
    with pytest.raises(ValueError, match="size"):
        quickstart.main(["--month", "2027-01", "--hour", "00"])


def test_empty_parquet_fails(catalog):
    entries, _ = catalog
    path = Path("empty.parquet")
    pq.write_table(pa.table({"slug": []}), path)
    add_file(entries, path, "polymarket", "trades")
    with pytest.raises(ValueError, match="Empty Parquet"):
        quickstart.main(["--month", "2027-01", "--require-all"])


@pytest.mark.parametrize("value", ["2027-01-02", "2027-13", "2027-00", "invalid"])
def test_invalid_month(value):
    with pytest.raises(SystemExit) as exc:
        quickstart.main(["--month", value])
    assert exc.value.code == 2


@pytest.mark.parametrize("available", [False, True])
def test_readme_examples(catalog, capsys, available):
    entries, _ = catalog
    if available:
        path = Path("book.parquet")
        pq.write_table(pa.table({
            "exchange_ts_ms": [1000], "local_ts_us": [1000000],
            "market_slug": ["sample-market"],
            "bids_json": ['[{"px":{"value":"0.42"},"qty":"25"}]'],
            "offers_json": ['[{"px":{"value":"0.54"},"qty":"75"}]'],
        }), path)
        day = quickstart.datetime.now(quickstart.timezone.utc).strftime("%Y-%m-01")
        add_file(entries, path, "polymarket_us", "book_snapshots", day=day)
    readme = Path(__file__).resolve().parents[1] / "README.md"
    examples = re.findall(r"```python\n(.*?)\n```", readme.read_text(encoding="utf-8"), re.S)
    assert len(examples) == 2
    for snippet in examples:
        exec(compile(snippet, str(readme), "exec"), {})
    output = capsys.readouterr().out
    assert "example-series" in output
    assert ("sample-market 1000 0.42 0.54" if available else "No book snapshots") in output
