"""PyPI and public GitHub packaging compliance checks for preddata-sdk."""

from __future__ import annotations

import tomllib
from pathlib import Path

from preddata import __version__

SDK_ROOT = Path(__file__).resolve().parents[1]
GITHUB_UTM = "?utm_source=github&utm_medium=referral&utm_campaign=sdk"

DISALLOWED_DISCLAIMERS = (
    "pending a formal license",
    "license-restricted",
    "unrestricted venues",
    "unrestricted live venues",
)


def test_pyproject_metadata_is_pypi_compliant_and_uniform_across_all_8_venues() -> None:
    pyproject_text = (SDK_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    data = tomllib.loads(pyproject_text)
    project = data["project"]

    assert project["name"] == "preddata-sdk"
    assert project["version"] == __version__ == "0.2.1"
    readme = (SDK_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"preddata-sdk=={__version__}" in readme
    assert "python -m preddata.quickstart" in readme
    from preddata.quickstart import main
    assert callable(main)
    assert project["readme"] == "README.md"
    assert project["license"] == {"text": "MIT"}
    assert data["build-system"]["build-backend"] == "hatchling.build"

    # Uniform venue coverage across all 8 live venues (including Kalshi)
    keywords = [k.lower() for k in project["keywords"]]
    for expected_kw in ("polymarket", "polymarket-us", "kalshi", "hyperliquid", "popdex"):
        assert expected_kw in keywords, f"Missing keyword {expected_kw!r} in sdk/pyproject.toml"

    # Zero unapproved disclaimers or private/forbidden leaks in pyproject.toml
    lower_pyproject = pyproject_text.lower()
    for phrase in DISALLOWED_DISCLAIMERS:
        assert phrase not in lower_pyproject
    assert "pinnapi" not in lower_pyproject
    assert "abacus" not in lower_pyproject

    # SEO Experiment Plan Test #4 PyPI referral UTM
    assert (
        project["urls"]["Documentation"]
        == "https://sardaukar.ai/docs/quickstart/?utm_source=pypi&utm_medium=referral&utm_campaign=sdk"
    )
    assert project["urls"]["Homepage"] == "https://sardaukar.ai"


def test_readme_and_license_are_compliant_for_public_github_and_pypi() -> None:
    readme = (SDK_ROOT / "README.md").read_text(encoding="utf-8")
    lower_readme = readme.lower()
    license_text = (SDK_ROOT / "LICENSE").read_text(encoding="utf-8")

    # Zero unapproved disclaimers or private/forbidden leaks
    for phrase in DISALLOWED_DISCLAIMERS:
        assert phrase not in lower_readme, f"Disallowed disclaimer phrase found in README: {phrase!r}"
    assert "pinnapi" not in lower_readme
    assert "abacus" not in lower_readme

    # Uniform presentation of all 8 live venues + KalshiBookReplayer + Cross-Venue Event Mapping
    for label in (
        "Polymarket Global",
        "Polymarket US",
        "Kalshi",
        "KalshiBookReplayer",
        "Hyperliquid HIP-4",
        "Hyperliquid HIP-3",
        "Hyperliquid Main-Dex Perps",
        "Hyperliquid Spot",
        "PopDEX",
        "Cross-Venue Event Mapping",
    ):
        assert label in readme, f"Missing {label!r} in sdk/README.md"

    # Structured GitHub referral UTM backlinks to all 8 venues, cross-venue mapping, 3 docs, research hub & 4 studies
    required_paths = (
        "/datasets/polymarket-tick-data/",
        "/datasets/polymarket-us/",
        "/datasets/kalshi/",
        "/datasets/cross-venue-event-mapping/",
        "/datasets/hyperliquid-hip4/",
        "/datasets/hyperliquid-hip3/",
        "/datasets/hyperliquid-perps/",
        "/datasets/hyperliquid-spot/",
        "/datasets/popdex/",
        "/docs/quickstart/",
        "/docs/orderbook-replay/",
        "/docs/duckdb-parquet-recipes/",
        "/research/",
        "/research/hip4-wallet-concentration/",
        "/research/hip3-weekend-basis/",
        "/research/polymarket-election-wallet-concentration/",
        "/research/kalshi-orderbook-liquidity/",
    )
    for path in required_paths:
        expected_url = f"https://sardaukar.ai{path}{GITHUB_UTM}"
        assert expected_url in readme, f"Missing GitHub UTM backlink {expected_url} in sdk/README.md"

    # Pricing anchor links must put query parameters BEFORE #pricing so browser scroll & UTM tracking both work
    assert f"https://sardaukar.ai/{GITHUB_UTM}#pricing" in readme
    assert "#pricing?utm_" not in readme

    # MIT License file present
    assert "MIT License" in license_text
    assert "Sardaukar Data" in license_text


def test_sdk_source_and_tests_never_reference_private_feeds() -> None:
    for path in list((SDK_ROOT / "src").rglob("*.py")) + list((SDK_ROOT / "tests").rglob("*.py")):
        if path.name == "test_packaging_compliance.py":
            continue
        text = path.read_text(encoding="utf-8").lower()
        assert "pinnapi" not in text, f"Private feed name leaked into public SDK file: {path}"
        assert "abacus" not in text, f"Forbidden IP reference in SDK file: {path}"
