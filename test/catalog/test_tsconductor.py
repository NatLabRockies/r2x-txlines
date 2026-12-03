"""Verify TS Conductor sheet extraction and catalog projection."""

from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from transmissionlines.catalog.tsconductor import extract_ts_conductor


RAW = Path(__file__).resolve().parents[2] / "data/raw/conductors/tsconductor"
GREATBLUE = RAW / "120 KCMIL_GreatBlue_ AECC_M1_TS_119.7kcmil_spec_2026_03_06.pdf"
BERSFORT = RAW / "1608 KCMIL_Bersfort_AECC_TW_M3_TS_1608.3kcmil_spec_2026-03-06.pdf"
TAUMSAUK = RAW / "1962 KMCIL_TaumSauk_AECC_TW_M3_TS_1962.3kcmil_spec_2025_10_20.pdf"
BEAVERCREEK = RAW / "1232 KCMIL_BeaverCreek_AECC_TW_M3_TS_1232.3kcmil_spec_2025_10_21.pdf"


def test_ts_sheet_projects_source_units_and_conditions() -> None:
    record, provenance = extract_ts_conductor(GREATBLUE)
    assert record.record_id == "AECC:119.65:greatblue:m1"
    assert (record.family, record.codeword, record.variant) == ("AECC", "GreatBlue", "m1")
    assert record.diameter_inch == pytest.approx(0.398)
    assert record.rated_strength_lb == Decimal("10510")
    assert record.weight_lb_kft == Decimal("136.21")
    assert record.aluminum_area_in2 == Decimal("0.09397")
    assert record.total_area_in2 == Decimal("0.12441")
    assert record.gmr_ft == Decimal("0.0141")
    assert record.dc_resistance_20c_ohm_kft == Decimal("0.7264") / Decimal("5.28")
    assert record.ac_resistance_75c_ohm_kft == Decimal("0.8896") / Decimal("5.28")
    assert record.ampacity_180c_a == Decimal("451")
    assert record.ampacity_200c_a == Decimal("473")
    assert record.ampacity_75c_a is None
    assert record.capacitance_reactance_mohm_kft == pytest.approx(0.122 * 5.28)
    gmr = next(item for item in provenance if item.field == "gmr_ft")
    assert gmr.source_header == "GMR (estimated)"
    assert gmr.method == "estimated"
    assert "estimated" in gmr.note.lower()
    assert all(item.source_sha256 == record.source_id and item.page == 1 for item in provenance)


@pytest.mark.parametrize(
    ("path", "variant", "codeword"),
    [(BERSFORT, "tw-m3", "Bersfort"), (TAUMSAUK, "tw-m3", "TaumSauk")],
)
def test_ts_sheet_accepts_recorded_design_and_title_variations(path, variant, codeword) -> None:
    record, _ = extract_ts_conductor(path)
    assert record.variant == variant
    assert record.codeword == codeword
    assert record.record_id.startswith(f"AECC:{record.size}:{codeword.casefold()}:")


def test_ts_reactances_convert_50_hz_to_catalog_60_hz() -> None:
    record, provenance = extract_ts_conductor(BEAVERCREEK)
    assert record.internal_reactance_ohm_kft == pytest.approx((0.325 / 5.28) * 60 / 50)
    assert record.capacitance_reactance_mohm_kft == pytest.approx((0.107 * 5.28) * 50 / 60)
    reactance = next(item for item in provenance if item.field == "internal_reactance_ohm_kft")
    assert reactance.method == "derived"
    assert "50 Hz" in reactance.note and "60 Hz" in reactance.note


def test_ts_sheet_rejects_missing_required_measurement(tmp_path: Path) -> None:
    pdf = tmp_path / "missing.pdf"
    with pymupdf.open(GREATBLUE) as document:
        (measurement,) = document[0].search_for("10.109")
        document[0].add_redact_annot(measurement)
        document[0].apply_redactions()
        document.save(pdf)
    with pytest.raises(ValueError, match="Overall Diameter"):
        extract_ts_conductor(pdf)
