"""Check unpublished, source-backed conductor candidates."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from transmissionlines.catalog.pdf_tables import extract
from transmissionlines.catalog.conductor_staging import stage_acss, stage_sources
from transmissionlines.catalog.mechanical_area import resolve_areas


PDF = Path(__file__).resolve().parents[2] / "data/raw/conductors/southwire/ACSS.pdf"


def test_acss_stages_only_printed_strengths_with_stable_ids() -> None:
    rows = extract(PDF)
    staged = stage_acss(rows)

    partridge = {item.variant: item for item in staged if item.source.codeword == "Partridge"}
    assert {grade: item.rated_strength_lb for grade, item in partridge.items()} == {
        "standard": Decimal("8880"), "high": Decimal("9730"), "hs285": Decimal("11400")
    }
    assert partridge["hs285"].record_id == "ACSS:266.8:partridge:26/7:hs285"
    assert partridge["hs285"].strength_cell is partridge["hs285"].source.cells["strength_hs285_lb"]
    assert {item.record_id for item in staged} == {item.record_id for item in stage_acss(reversed(rows))}
    assert len({item.record_id for item in staged}) == len(staged)


def test_acss_rejects_duplicate_identity() -> None:
    row = extract(PDF)[0]

    with pytest.raises(ValueError, match="duplicate conductor ID"):
        stage_acss([row, row])


def test_existing_acsr_construction_keys_remain_candidate_ids() -> None:
    base = PDF.parent
    acsr = extract(base / "ACSR.pdf")[0]
    acsr_aw = extract(base / "ACSR_AW.pdf")[0]

    staged = stage_sources(acsr=[acsr], acsr_aw=[acsr_aw])

    assert {item.record_id for item in staged.candidates} == {acsr.row_key, acsr_aw.row_key}


def test_source_staging_keeps_constructions_and_missing_grades_distinct() -> None:
    base = PDF.parent
    result = stage_sources(
        acsr=extract(base / "ACSR.pdf"),
        acsr_aw=extract(base / "ACSR_AW.pdf"),
        acss=extract(PDF),
        aac=extract(base / "AAC.pdf"),
        accc=extract(PDF.parents[1] / "ctcglobal/ACCC_ctc_us_size_us_units.pdf"),
        hs285_tw=extract(base / "ACSS Hs285.pdf"),
    )
    assert len({item.record_id for item in result.candidates}) == len(result.candidates)
    assert {(item.family, item.variant) for item in result.candidates} >= {
        ("ACSR", "standard"), ("ACSR/AW", "high"), ("ACSS", "hs285"),
        ("AAC", "standard"), ("ACCC", "uls"), ("ACSS/TW", "hs285"),
    }
    assert len([item for item in result.candidates if item.family == "ACCC" and item.variant == "uls"]) == 20
    irving = {item.variant: item for item in result.candidates if item.codeword == "IRVING"}
    assert irving["uls"].weight_total_lb_kft == irving["standard"].weight_total_lb_kft == Decimal("648.3")
    assert irving["uls"].weight_basis == "shared_approximation"
    assert irving["uls"].weight_cell is irving["standard"].weight_cell
    assert all(item.source.page in (3, 5) for item in result.candidates if item.family == "ACSS/TW")
    assert any(item.codeword is None and item.source.page == 5 for item in result.candidates)
    assert any(issue.reason == "missing_strength" for issue in result.issues)


def test_round_wire_area_prefers_verified_family_tw_and_derives_without_match() -> None:
    partridge = next(row for row in extract(PDF) if row.codeword == "Partridge")
    source = stage_sources(acss=[partridge])
    tw = extract(PDF.with_name("ACSS TW.pdf"))
    selected = resolve_areas(source, acss_tw=tw)
    from_tw = selected.records[0].area
    assert from_tw is not None
    assert from_tw.total.method == "cross_pdf"
    assert from_tw.total.source_rows[0].source_file == PDF.with_name("ACSS TW.pdf")
    assert from_tw.total.value == from_tw.total.source_rows[0].numeric("total_area_in2")

    derived = resolve_areas(source).records[0].area
    assert derived is not None
    assert derived.total.method == "derived"
    assert derived.total.value == derived.aluminum.value + derived.core.value
    assert {item.field for item in derived.total.input_cells} == {
        "stranding", "strand_diameter_al_in", "strand_diameter_steel_in"
    }


def test_area_missing_geometry_and_incompatible_tw_are_audited() -> None:
    partridge = next(row for row in extract(PDF) if row.codeword == "Partridge")
    tw = next(row for row in extract(PDF.with_name("ACSS TW.pdf"))
              if row.codeword == "Partridge" and row.size == partridge.size)
    cells = dict(tw.cells)
    cells["total_area_in2"] = replace(cells["total_area_in2"], raw="100")
    invalid = resolve_areas(stage_sources(acss=[partridge]), acss_tw=[replace(tw, cells=cells)])
    assert invalid.records[0].area is not None
    assert invalid.records[0].area.total.method == "derived"
    assert any(issue.reason == "incompatible_tw_area" for issue in invalid.issues)

    source_cells = dict(partridge.cells)
    source_cells["strand_diameter_steel_in"] = replace(source_cells["strand_diameter_steel_in"], raw=None)
    missing = resolve_areas(stage_sources(acss=[replace(partridge, cells=source_cells)]))
    assert missing.records[0].area is None
    assert any(issue.reason == "missing_geometry" for issue in missing.issues)


def test_tw_material_split_must_match_round_wire_geometry() -> None:
    partridge = next(row for row in extract(PDF) if row.codeword == "Partridge")
    tw = next(row for row in extract(PDF.with_name("ACSS TW.pdf"))
              if row.codeword == "Partridge" and row.size == partridge.size)
    cells = dict(tw.cells)
    cells["aluminum_area_in2"] = replace(cells["aluminum_area_in2"], raw="0.01")

    result = resolve_areas(stage_sources(acss=[partridge]), acss_tw=[replace(tw, cells=cells)])

    assert result.records[0].area is not None
    assert result.records[0].area.total.method == "derived"
    assert any(issue.reason == "incompatible_tw_area" for issue in result.issues)


def test_overlapping_and_duplicate_tw_keys_are_not_silently_resolved() -> None:
    partridge = next(row for row in extract(PDF) if row.codeword == "Partridge")
    tw = next(row for row in extract(PDF.with_name("ACSS TW.pdf"))
              if row.codeword == "Partridge" and row.size == partridge.size)
    cells = dict(tw.cells)
    cells["total_area_in2"] = replace(cells["total_area_in2"],
                                       raw=str(tw.numeric("total_area_in2") + Decimal("0.001")))
    conflicting = replace(tw, cells=cells)
    staged = stage_sources(acss=[partridge])

    overlap = resolve_areas(staged, acss_tw=[tw], acsr_tw=[conflicting])
    assert overlap.records[0].area is not None
    assert overlap.records[0].area.total.source_rows == (tw,)
    assert any(issue.reason == "tw_area_disagreement" for issue in overlap.issues)

    duplicated = resolve_areas(staged, acss_tw=[tw, tw])
    assert duplicated.records[0].area is not None
    assert duplicated.records[0].area.total.method == "derived"
    assert any(issue.reason == "ambiguous_tw_area" for issue in duplicated.issues)


def test_printed_tw_differences_retain_both_sources_and_magnitudes() -> None:
    base = PDF.parent
    acsr_tw = extract(base / "ACSR_TW.pdf")
    acss_tw = extract(base / "ACSS TW.pdf")
    finch = next(row for row in extract(PDF) if row.codeword == "Finch")
    result = resolve_areas(stage_sources(acss=[finch]), acsr_tw=acsr_tw, acss_tw=acss_tw)

    difference = next(issue for issue in result.issues if issue.reason == "tw_area_rounding_difference")
    assert {row.table: value for row, value in difference.source_values} == {
        "ACSR/TW": Decimal("0.9851"), "ACSS/TW": Decimal("0.9852")
    }
    assert result.records[0].area is not None
    assert result.records[0].area.total.source_rows[0].table == "ACSS/TW"


@pytest.mark.parametrize(
    ("difference", "reason"),
    [("0.0006", "tw_area_rounding_difference"), ("0.0007", "tw_area_disagreement")],
)
def test_tw_total_comparison_tolerance_includes_boundary(difference: str, reason: str) -> None:
    partridge = next(row for row in extract(PDF) if row.codeword == "Partridge")
    tw = next(row for row in extract(PDF.with_name("ACSS TW.pdf"))
              if row.codeword == "Partridge" and row.size == partridge.size)
    cells = dict(tw.cells)
    original_total = tw.numeric("total_area_in2")
    assert original_total is not None
    alternate_total = original_total + Decimal(difference)
    cells["total_area_in2"] = replace(cells["total_area_in2"], raw=str(alternate_total))

    result = resolve_areas(stage_sources(acss=[partridge]), acss_tw=[tw], acsr_tw=[replace(tw, cells=cells)])

    issue = next(issue for issue in result.issues if issue.reason in
                 {"tw_area_rounding_difference", "tw_area_disagreement"})
    assert issue.reason == reason
    assert [value for _, value in issue.source_values] == [original_total, alternate_total]


def test_incompatible_preferred_tw_reports_values_before_using_fallback() -> None:
    base = PDF.parent
    bluebird = next(row for row in extract(base / "ACSR.pdf") if row.codeword == "Bluebird")
    result = resolve_areas(stage_sources(acsr=[bluebird]),
                           acsr_tw=extract(base / "ACSR_TW.pdf"),
                           acss_tw=extract(base / "ACSS TW.pdf"))

    area = result.records[0].area
    assert area is not None
    assert bluebird.page == 3
    assert bluebird.cells["stranding"].raw == "84/19"
    assert bluebird.cells["strand_diameter_al_in"].raw == ".1602"
    assert area.total.method == "cross_pdf"
    assert area.total.source_rows[0].table == "ACSS/TW"
    assert area.total.source_rows[0].page == 3
    assert area.aluminum.value == Decimal("1.6933")
    assert area.total.value == Decimal("1.8309")
    rejected = next(issue for issue in result.issues if issue.reason == "incompatible_tw_area")
    assert rejected.field == "aluminum_area_in2"
    assert rejected.source_values[0][0] is bluebird
    assert abs(rejected.source_values[0][1] - Decimal("1.693145150034126542536331184")) < Decimal("0.000000000001")
    assert rejected.source_values[1][0].table == "ACSR/TW"
    assert rejected.source_values[1][0].page == 3
    assert rejected.source_values[1][1] == Decimal("1.0934")
    assert rejected.source_values[1][0].numeric("total_area_in2") == Decimal("1.8312")


def test_accc_uls_area_reuses_assumed_core_and_aac_published_area() -> None:
    accc = next(row for row in extract(PDF.parents[1] / "ctcglobal/ACCC_ctc_us_size_us_units.pdf")
                if row.codeword == "IRVING")
    aac = extract(PDF.with_name("AAC.pdf"))[0]
    result = resolve_areas(stage_sources(accc=[accc], aac=[aac]))
    standard, uls = (next(record.area for record in result.records if record.candidate.family == "ACCC"
                          and record.candidate.variant == variant) for variant in ("standard", "uls"))
    assert standard is not None and uls is not None
    assert uls.total.value == standard.total.value
    assert uls.core.method == "assumed"
    assert uls.core.source_rows == (accc,)
    published = next(record.area for record in result.records if record.candidate.family == "AAC")
    assert published is not None
    assert published.total.method == "published"
    assert published.core is None


def test_full_source_inventory_resolves_or_reports_every_candidate() -> None:
    base = PDF.parent
    staged = stage_sources(
        acsr=extract(base / "ACSR.pdf"),
        acsr_aw=extract(base / "ACSR_AW.pdf"),
        acss=extract(PDF), aac=extract(base / "AAC.pdf"),
        accc=extract(PDF.parents[1] / "ctcglobal/ACCC_ctc_us_size_us_units.pdf"),
        hs285_tw=extract(base / "ACSS Hs285.pdf"),
    )
    result = resolve_areas(staged, acsr_tw=extract(base / "ACSR_TW.pdf"),
                           acss_tw=extract(base / "ACSS TW.pdf"))
    assert len(result.records) == len(staged.candidates)
    assert all(record.area is not None or any(issue.row_key == record.candidate.source.row_key
                                               for issue in result.issues) for record in result.records)
    assert any(record.area is not None and record.area.total.method == "cross_pdf"
               for record in result.records)
    assert any(record.area is not None and record.area.total.method == "derived"
               for record in result.records)
