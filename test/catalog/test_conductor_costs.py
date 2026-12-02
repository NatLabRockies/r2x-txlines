"""Verify supplemental conductor cost identity matching."""

import json

import pandas as pd
import pytest

from transmissionlines.catalog.conductor_costs import match_conductor_costs
from transmissionlines.catalog.validation import validate_catalog
from transmissionlines.user_api import build


def test_cost_matching_handles_duplicate_sources_and_numeric_size(tmp_path) -> None:
    conductors = pd.DataFrame([
        {"record_id": "one", "family": "ACSR", "codeword": "Waxwing", "size": "266.8"},
        {"record_id": "two", "family": "ACSS", "codeword": "Other", "size": "1/0"},
    ])
    costs = pd.DataFrame([
        {"family": "acsr", "code": "266.80_WAXWING", "conductor_cost_per_kft": 1,
         "installation_cost_per_kft": 2, "accessories_cost_per_kft": 3},
    ])
    path = tmp_path / "costs.csv"
    costs.to_csv(path, index=False)
    assert match_conductor_costs(path, conductors=conductors)[0]["record_id"] == "one"

    pd.concat([costs, costs]).to_csv(path, index=False)
    result = match_conductor_costs(path, conductors=conductors)
    assert [row["status"] for row in result] == ["ambiguous", "ambiguous"]
    assert all(row["record_id"] is None for row in result)


def test_cost_matching_rejects_invalid_input(tmp_path) -> None:
    path = tmp_path / "costs.csv"
    pd.DataFrame([{
        "family": "ACSR", "code": "bad_code", "conductor_cost_per_kft": 1,
        "installation_cost_per_kft": 2, "accessories_cost_per_kft": 3,
    }]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="invalid conductor cost identity"):
        match_conductor_costs(path, conductors=pd.DataFrame(
            columns=["record_id", "family", "codeword", "size"]
        ))


def test_declared_cost_file_must_exist(tmp_path, monkeypatch) -> None:
    catalog = build.open_catalog()
    catalog.repository.path = tmp_path
    monkeypatch.setattr(catalog.repository, "table", lambda name: pd.DataFrame())
    with pytest.raises(FileNotFoundError):
        catalog.conductor_cost_matches()


def test_catalog_validation_detects_cost_file_tampering(tmp_path) -> None:
    (tmp_path / "manifest.json").write_text(json.dumps({
        "supplemental_conductor_costs": {"file": "costs.csv", "sha256": "expected"},
    }))
    (tmp_path / "costs.csv").write_text("modified")
    assert "supplemental conductor costs checksum mismatch" in validate_catalog(tmp_path)
