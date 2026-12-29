"""PyPI & public GitHub packaging compliance checks for preddata-sdk v0.2.0."""

from __future__ import annotations

import tomllib
from pathlib import Path

from preddata import __version__

SDK_ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_metadata_is_pypi_compliant_and_excludes_kalshi() -> None:
    pyproject_text = (SDK_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    data = tomllib.loads(pyproject_text)
    project = data["project"]

    assert project["name"] == "preddata-sdk"
    assert project["version"] == __version__ == "0.2.0"
    assert project["readme"] == "README.md"
    assert project["license"] == {"text": "MIT"}
    assert data["build-system"]["build-backend"] == "hatchling.build"

    # Commercial redistribution compliance: ZERO Kalshi keywords/marketing in PyPI metadata
    keywords = [k.lower() for k in project["keywords"]]
    assert "kalshi" not in keywords
    assert "kalshi" not in pyproject_text.lower()

    # SEO Experiment Plan Test #4 PyPI referral UTM
    assert (
        project["urls"]["Documentation"]
        == "https://sardaukar.ai/docs/quickstart/?utm_source=pypi&utm_medium=referral&utm_campaign=sdk"
    )
    assert project["urls"]["Homepage"] == "https://sardaukar.ai"


def test_readme_and_license_are_compliant_for_public_github_and_pypi() -> None:
    readme = (SDK_ROOT / "README.md").read_text(encoding="utf-8")
    license_text = (SDK_ROOT / "LICENSE").read_text(encoding="utf-8")

    # Zero Kalshi public commercial marketing in README
    assert "kalshi" not in readme.lower()

    # Leads strictly with all 7 unrestricted live venues
    for venue_label in (
        "Polymarket Global",
        "Polymarket US",
        "Hyperliquid HIP-4",
        "Hyperliquid HIP-3",
        "Hyperliquid Main-Dex Perps",
        "Hyperliquid Spot",
        "PopDEX",
    ):
        assert venue_label in readme, f"Missing {venue_label} in sdk/README.md"

    # SEO Experiment Plan Test #4 GitHub referral UTM
    assert (
        "https://sardaukar.ai/docs/quickstart/?utm_source=github&utm_medium=referral&utm_campaign=sdk"
        in readme
    )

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
