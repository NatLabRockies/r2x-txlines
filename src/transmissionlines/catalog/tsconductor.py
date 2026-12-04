"""Extract and project individual TS Conductor specification sheets."""

import re
from decimal import Decimal
from pathlib import Path

import pymupdf

from transmissionlines.catalog.importer import sha256_file
from transmissionlines.catalog.pdf_tables import parse_numeric_cell
from transmissionlines.catalog.schemas import ConductorFieldProvenance, ConductorRecord


_TITLE = re.compile(r"^\d+(?:\.\d+)?\s+K(?:CM|MC)IL_(?P<codeword>[^_]+)_(?P<design>.+)$")
_DESIGNS = {
    ("AECC", "M1", "TS"): "m1",
    ("AECC", "TW", "M3", "TS"): "tw-m3",
    ("TW", "AECC", "M3", "TS"): "tw-m3",
}
_SECTIONS = ("Mechanical Specifications", "Conductor Geometry", "Electrical Specifications")
_AMPACITY = re.compile(r"@\s*(180|200)°C\s*,\s*&\s*A")
_KFT_PER_MILE = Decimal("5.28")
_LB_PER_KIP = Decimal("1000")
_CATALOG_FREQUENCY_HZ = Decimal("60")

# Catalog field, PDF property, printed metric unit, printed US unit.
_FIELDS = (
    ("size_kcmil", "Fully Annealed Al Cross-sectional Area*", "mm2", "kcmil"),
    ("diameter_inch", "Overall Diameter of Conductor", "mm", "in"),
    ("aluminum_area_in2", "Encapsulated Aluminum Cross-Sectional Area", "mm2", "in2"),
    ("core_area_in2", "Cross-sectional Area of Core (Exclude Encapsulation)", "mm2", "in2"),
    ("total_area_in2", "Cross-sectional Area of the Conductor (Exclude Covering)", "mm2", "in2"),
    ("core_diameter_in", "Diameter of Composite Core (Exclude Encapsulation)", "mm", "in"),
    ("weight_lb_kft", "Conductor Mass per unit length", "kg/km", "lb/kft"),
    ("rated_strength_lb", "Ultimate Tensile Strength of Conductor 1) ,2)", "kN", "kip"),
    ("gmr_ft", "GMR (estimated)", "mm", "ft"),
    ("dc_resistance_20c_ohm_kft", "DC Resistance at 20ºC (Fully Annealed Al 63% IACS)", "ohm/km", "ohm/mile"),
    ("ac_resistance_25c_ohm_kft", "AC Resistance at 25ºC", "ohm/km", "ohm/mile"),
    ("ac_resistance_75c_ohm_kft", "AC Resistance at 75ºC", "ohm/km", "ohm/mile"),
    ("internal_reactance_ohm_kft", "Inductive Reactance (Xa: internal flux+external flux radius 1 ft)", "ohm/km", "ohm/mile"),
    ("capacitance_reactance_mohm_kft", "Capacitive Reactance", "Mohm-km", "Mohm-mile"),
)


def _number(raw: str | None, *, property_name: str) -> Decimal:
    value = parse_numeric_cell(raw)
    if value is None or not value.is_finite() or value <= 0:
        raise ValueError(f"missing or invalid value for {property_name}: {raw!r}")
    return value


def _read_rows(page: pymupdf.Page) -> tuple[dict[str, list[str | None]], dict[str, str]]:
    tables = page.find_tables().tables
    if len(tables) != 1:
        raise ValueError("expected one TS specification table")
    rows: dict[str, list[str | None]] = {}
    ampacities: dict[str, str] = {}
    sections: list[str] = []
    section = ""
    in_ampacity = False
    for row in tables[0].extract():
        if len(row) != 9:
            raise ValueError("unexpected TS specification table layout")
        name = (row[0] or "").strip()
        if name in _SECTIONS:
            section = name
            sections.append(name)
            in_ampacity = False
            continue
        if name == "Notes":
            break
        if not section:
            continue
        if section == "Electrical Specifications" and (name == "Ampacity 4)" or not name):
            if name:
                in_ampacity = True
            if not in_ampacity or not row[5] or not row[7]:
                raise ValueError("missing TS ampacity or condition")
            match = _AMPACITY.fullmatch(row[7].strip())
            if not match or match.group(1) in ampacities:
                raise ValueError("unexpected or duplicate TS ampacity condition")
            _number(row[5], property_name=f"ampacity {match.group(1)} C")
            ampacities[match.group(1)] = row[5].strip()
            continue
        in_ampacity = False
        if not name or name in rows:
            raise ValueError(f"missing or duplicate TS property: {name!r}")
        rows[name] = row
    if tuple(sections) != _SECTIONS or set(ampacities) != {"180", "200"}:
        raise ValueError("unexpected TS specification sections or ampacities")
    return rows, ampacities


def _pair(
    rows: dict[str, list[str | None]], name: str, *, metric_unit: str, imperial_unit: str,
) -> tuple[Decimal, str]:
    if name not in rows:
        raise ValueError(f"missing TS property: {name}")
    row = rows[name]
    if row[6] != metric_unit or row[8] != imperial_unit:
        raise ValueError(f"unexpected units for {name}: {row[6]!r}, {row[8]!r}")
    _number(row[5], property_name=name)
    raw = row[7]
    value = _number(raw, property_name=name)
    if raw is None:
        raise ValueError(f"missing TS property: {name}")
    return value, raw


def extract_ts_conductor(path: str | Path) -> tuple[ConductorRecord, tuple[ConductorFieldProvenance, ...]]:
    """Extract one TS sheet into a catalog record and field-level provenance.

    Parameters
    ----------
    path : str or Path
        Individual TS Conductor specification PDF.

    Returns
    -------
    tuple[ConductorRecord, tuple[ConductorFieldProvenance, ...]]
        Catalog-ready record and the source of each populated field.

    Raises
    ------
    ValueError
        If the sheet identity, layout, measurements, or units are unsupported.
    """
    source = Path(path)
    digest = sha256_file(source)
    with pymupdf.open(source) as document:
        if len(document) != 1:
            raise ValueError(f"expected a one-page TS sheet: {source}")
        page = document[0]
        rows, ampacities = _read_rows(page)
        lines = [line.strip() for line in page.get_text(sort=True).splitlines() if line.strip()]
    try:
        title = lines[lines.index("DATA SHEET:") + 1]
    except (ValueError, IndexError) as exc:
        raise ValueError(f"missing TS conductor title: {source}") from exc
    match = _TITLE.fullmatch(title)
    if match is None:
        raise ValueError(f"unsupported TS conductor title: {title!r}")
    design = tuple(part.strip() for part in match.group("design").split("_"))
    if design not in _DESIGNS:
        raise ValueError(f"unsupported TS conductor design: {title!r}")
    variant = _DESIGNS[design]
    codeword = match.group("codeword").strip()
    frequency, _ = _pair(rows, "Frequency", metric_unit="Hz", imperial_unit="Hz")
    if _number(rows["Frequency"][5], property_name="Frequency") != frequency:
        raise ValueError(f"inconsistent TS frequency: {source}")

    values: dict[str, Decimal] = {}
    inputs: dict[str, tuple[str, str, str, str, str]] = {}
    for field, name, metric_unit, imperial_unit in _FIELDS:
        value, raw = _pair(rows, name, metric_unit=metric_unit, imperial_unit=imperial_unit)
        method, note = "published", ""
        if field == "rated_strength_lb":
            value *= _LB_PER_KIP
            method, note = "derived", "Convert kip to lb."
        elif field.endswith("_ohm_kft"):
            value /= _KFT_PER_MILE
            method, note = "derived", "Convert ohm/mile to ohm/kft."
        elif field == "capacitance_reactance_mohm_kft":
            value *= _KFT_PER_MILE
            method, note = "derived", "Convert Mohm-mile to Mohm-kft."
        if field == "gmr_ft":
            method, note = "estimated", "Manufacturer identifies GMR as estimated."
        if field == "internal_reactance_ohm_kft":
            value *= _CATALOG_FREQUENCY_HZ / frequency
            note += f" Includes internal and external flux at 1 ft; normalize {frequency} Hz to 60 Hz."
        elif field == "capacitance_reactance_mohm_kft":
            value *= frequency / _CATALOG_FREQUENCY_HZ
            note += f" Normalize {frequency} Hz to 60 Hz."
        elif field.startswith("ac_resistance_"):
            note += f" Manufacturer frequency: {frequency} Hz."
        values[field] = value
        inputs[field] = (name, raw, imperial_unit, method, note)
    size = format(values["size_kcmil"].normalize(), "f")
    slug = codeword.casefold().replace(" ", "-")
    record_id = f"AECC:{size}:{slug}:{variant}"
    record = ConductorRecord(
        record_id=record_id, source_id=digest, family="AECC", codeword=codeword,
        size=size, variant=variant,
        ampacity_180c_a=Decimal(ampacities["180"]),
        ampacity_200c_a=Decimal(ampacities["200"]),
        **values,
    )
    provenance: list[ConductorFieldProvenance] = []
    for field, (header, raw, unit, method, note) in inputs.items():
        provenance.append(ConductorFieldProvenance(
            record_id=record_id, field=field, method=method, source_id=digest,
            row_key=record_id, source_sha256=digest, page=1, source_field=header,
            source_header=header, raw_value=raw, unit=unit,
            input_fields=("Frequency",) if "reactance" in field else (), note=note,
        ))
    for field, raw, unit, note in (
        ("size", inputs["size_kcmil"][1], "kcmil", ""),
        ("family", title, None, "Design family from title."),
        ("codeword", title, None, "Codeword from title."),
        ("variant", title, None, "Design variant from title."),
        ("ampacity_180c_a", ampacities["180"], "A", f"180 C; source conditions in footnote 4, {frequency} Hz."),
        ("ampacity_200c_a", ampacities["200"], "A", f"200 C; source conditions in footnote 4, {frequency} Hz."),
    ):
        header = "Ampacity 4)" if field.startswith("ampacity_") else (
            "Fully Annealed Al Cross-sectional Area*" if field == "size" else "DATA SHEET"
        )
        provenance.append(ConductorFieldProvenance(
            record_id=record_id, field=field, method="published", source_id=digest,
            row_key=record_id, source_sha256=digest, page=1, source_field=header,
            source_header=header, raw_value=raw, unit=unit, note=note,
        ))
    return record, tuple(provenance)
