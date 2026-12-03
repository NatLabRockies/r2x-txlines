# Versioned catalogs

`v2` is the default catalog for `open_catalog()` and the catalog-backed
examples. It contains 864 PDF-backed conductors alongside the non-conductor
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
workbook and 164 individual PDF checksums. Its manifest contains source and table hashes,
schema and parser versions, and row counts. `conductor_provenance.parquet` retains
field-level source cells and derivation notes; `conductor_issues.parquet` retains
the printed TW differences, absent ULS strengths, and rejected Bluebird transfer.
The ACCC sources are the [CTC US-size PDF](../raw/conductors/ctcglobal/ACCC_ctc_us_size_us_units.pdf)
and the [CTC international-size PDF](../raw/conductors/ctcglobal/ACCC_ctc_international_size_us_units.pdf),
both in US units. International-size rows are additional designs, not aliases
for US-size rows. A ULS record is included only when its strength is published;
ULS weight and core geometry use the standard-row values as approximations.
The source sheets specify 60 Hz and 50 Hz respectively for reactance and
ampacity conditions; check the source conditions before comparing ratings.
The TS Conductor AECC records come from 155 individual sheets in
[`tsconductor/`](../raw/conductors/tsconductor/); the two overview PDFs are not
additional conductor records. The supplier labels its GMR values as estimated;
`gmr_method="manufacturer-estimated"` identifies these values.
Most TS sheets specify 60 Hz; BeaverCreek specifies 50 Hz. Reactances are
normalized to 60 Hz, while resistance and ampacity remain at the source
frequency. The sheets report ampacity at 180 and 200 C, not 75 C. Consult
field provenance and source notes before using these values. The sheets state
that metric units govern; the catalog uses their printed US-unit values, which
may differ slightly from a conversion of the printed metric values.
`conductor_crosswalk.parquet` maps only unique exact legacy identities and records
unmapped, ambiguous, and excluded cases for audit only. Unresolved rows remain
unmapped; reviewing them is not required for new v2 selections.
Temperature-specific electrical fields are explicit; ACCC resistance values are
converted from ohm/mile to ohm/kft, with original values in provenance. The
HS285 TW electrical pages are joined to geometry pages by section, codeword,
size, and type; their source pages remain distinct in the provenance sidecar.
Missing measurements remain null rather than inferred.

For runtime use, select a v2 row with `CatalogRepository.select_exact`, then
validate it with `ConductorV2Record` and pass it to `conductor_from_record`.
The builder converts `weight_lb_kft` to lbf/kft, `rated_strength_lb` to lbf,
and `total_area_in2` to in2 quantities. It maps AC resistance at 75 C, then
50 C, then 25 C; unqualified ampacity uses only the 75 C published column.
The 200 C ratings remain available on the selected v2 record, not substituted
into an unqualified equipment field. Modulus and thermal expansion are not
mapped into the catalog and must come from sag inputs.

Validate the built catalog and original source artifacts with:

```powershell
python -c "from transmissionlines.catalog.validation import require_valid_catalog; require_valid_catalog('data/catalog/v2', source_root='.')"
```
