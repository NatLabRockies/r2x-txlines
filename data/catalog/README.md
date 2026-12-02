# Versioned catalogs

`v2` is the default catalog for `open_catalog()` and the catalog-backed
examples. It contains 641 PDF-backed conductors alongside the non-conductor
tables from v1. V2 is for new selections only. Existing v1 catalog references
remain bound to v1; open that catalog explicitly with
`open_catalog('data/catalog/v1')` when reading them. No old conductor ID is
automatically redirected to v2.

`v1` is generated from `data/raw/Tower_geometries_DB.xlsx` using the catalog
adapter in `transmissionlines.catalog.importer`. It contains normalized
Parquet tables for the geometry, phase positions, ground-wire positions,
conductors, ground wires, states, state borders, and original line dataset.

The manifest records the source checksum and table schemas. Validate it with:

```powershell
python -c "from transmissionlines.catalog import validate_catalog; assert not validate_catalog('data/catalog/v1')"
```

`v2` replaces only the conductor table with checked PDF-backed candidates. All
other v1 Parquet tables are copied unchanged. Generate it once with:

```powershell
python scripts/build_conductor_catalog_v2.py
```

The build refuses to overwrite an existing v2 directory and checks the pinned
workbook and eight PDF checksums. Its manifest contains source and table hashes,
schema and parser versions, and row counts. `conductor_provenance.parquet` retains
field-level source cells and derivation notes; `conductor_issues.parquet` retains
the printed TW differences, absent ULS strengths, and rejected Bluebird transfer.
The ACCC source is the [CTC US-size PDF](../raw/conductors/ctcglobal/ACCC_ctc_us_size_us_units.pdf).
`conductor_crosswalk.parquet` maps only unique exact legacy identities and records
unmapped, ambiguous, and excluded cases for audit only. Unresolved rows remain
unmapped; reviewing them is not required for new v2 selections.
Temperature-specific electrical fields are explicit; ACCC resistance values are
converted from ohm/mile to ohm/kft, with original values in provenance. The
HS285 TW electrical pages are joined to geometry pages by section, codeword,
size, and type; their source pages remain distinct in the provenance sidecar.
Missing measurements remain null rather than inferred.

### Supplemental REFA conductor costs

The bundled v2 snapshot also contains three costs in dollars per kft:
conductor, installation, and accessories. The source is the user-provided
`conductors_template.xlsx`, identified as REFA/GridLab data. The
[REFA website](https://gridintegration.lbl.gov/refa) credits the tool's work
to Lawrence Berkeley National Laboratory. The source workbook's SHA-256 and
the extracted cost CSV's SHA-256 are in the v2 manifest. Cost date and currency
beyond the workbook's `$` symbol are not specified; these values are not
current supplier quotes.

The workbook's `Type` and `Code` are matched against v2 family, codeword, and
numeric size, ignoring case and numeric formatting. A cost is attached only
when both the workbook identity and catalog identity are unique. No technical
properties are replaced. Ambiguous variants and unmatched rows receive no
cost, and `catalog.conductor_cost_matches()` reports every workbook row with
its match status. With the supplied workbook, 35 rows match, 27 are ambiguous,
and 108 are unmatched. Filtering the conductor list does not change matching.

```python
from transmissionlines.user_api import build

catalog = build.open_catalog()
record = catalog.select("conductors", "ACSR:266.8:waxwing:standard:18/1")
print(record.conductor_cost_per_kft, record.installation_cost_per_kft)
report = catalog.conductor_cost_matches()
```

The supplement is optional for other catalog snapshots, including regenerated
v2 catalogs, and is not included in the PDF catalog builder. A catalog
declaring the supplement requires its CSV to be present; validation checks its
checksum.

For runtime use, select a v2 row with `CatalogRepository.select_exact`, then
validate it with `ConductorV2Record` and pass it to `conductor_from_record`.
The builder converts `weight_lb_kft` to lbf/kft, `rated_strength_lb` to lbf,
and `total_area_in2` to in2 quantities. It maps AC resistance at 75 C, then
50 C, then 25 C; unqualified ampacity uses only the 75 C published column.
The 200 C ratings remain available on the selected v2 record, not substituted
into an unqualified equipment field. Modulus and thermal expansion are not
published by this catalog and must come from sag inputs.

Validate the built catalog and original source artifacts with:

```powershell
python -c "from transmissionlines.catalog.validation import require_valid_catalog; require_valid_catalog('data/catalog/v2', source_root='.')"
```
