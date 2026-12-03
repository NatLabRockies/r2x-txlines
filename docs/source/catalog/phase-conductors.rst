Phase Conductors
================

The default v2 catalog contains 864 PDF-backed conductors. Select a specific
``record_id`` or an exact combination of family, codeword, size, and variant;
see :doc:`../how-to/conductor`. The ``ACCC`` family has standard and ULS
variants, ACSS has strength variants, and ACSS/TW contains shaped-wire rows. A codeword
alone is not a unique selector. The PDF-backed fields include weight (lb/kft),
rated breaking strength (lb), total material area (in2), and temperature-specific
resistance and ampacity. Missing measurements remain null. ``ConductorRecord``
retains the original conditions; the runtime equipment maps weight and strength
to force units (lbf/kft and lbf) and only a published 75 C ampacity to the
unqualified ``ampacity`` field.

.. list-table:: Default v2 phase-conductor inventory
   :header-rows: 1
   :widths: 22 12 66

   * - Family
     - Rows
     - Variants and published electrical conditions
   * - AAC
     - 56
     - 75 C AC resistance and ampacity; 20 C DC resistance
   * - ACCC
     - 116
     - Standard and ULS; 25/200 C AC resistance, 75/180/200 C ampacity
   * - ACSR
     - 68
     - 75 C AC resistance and ampacity; 20 C DC resistance
   * - ACSR/AW
     - 61
     - 75 C AC resistance and ampacity; 20 C DC resistance
   * - ACSS
     - 192
     - Standard, high, and HS285; 75 C AC resistance, 200 C ampacity
   * - ACSS/TW
     - 216
     - Shaped-wire variants; 25/50/75 C AC resistance, 75/200 C ampacity
   * - AECC
     - 155
     - TS Conductor M1 and TW M3; 25/75 C AC resistance, 180/200 C ampacity

ACCC includes US-size and international-size designs from the CTC sheets in US
units; they are separate designs, not aliases. ULS rows exist only where the
sheet publishes a ULS strength. Their weight and core geometry use the
standard-row values as approximations. The US-size sheet specifies 60 Hz and
the international-size sheet 50 Hz for reactance and ampacity conditions;
consult the source conditions before comparing ratings.

The AECC sheets label their GMR values as estimated. The catalog reports
``manufacturer-estimated`` and the builder warns when using these values.
Source provenance records this distinction. Most AECC sheets use
60 Hz; BeaverCreek uses 50 Hz. Its reactances are normalized to 60 Hz, while
its resistance and ampacity retain their source frequency and conditions.
AECC sheets do not provide a 75 C ampacity, so that catalog field remains null.

Selecting a v2 record
---------------------

Use the full ``record_id`` or include ``variant`` when a family and codeword
identify multiple constructions. For example:

.. code-block:: python

   from transmissionlines.user_api import build

   catalog = build.open_catalog()
   choices = catalog.conductors(family="ACSR", diameter_min_in=1.19,
                                diameter_max_in=1.20)
   print(catalog.format_choices(choices))
   conductor = build.conductor(catalog, record_id="ACSR:954:cardinal:standard:54/7")

``build.conductor`` requires an exact ID rather than selecting a variant
implicitly. The builder prefers published AC resistance at 75 C,
then 50 C, then 25 C; it does not substitute a 200 C or generic value when
these are absent. Missing measurements remain ``None``. Consult the record's
temperature-specific columns and provenance before using ratings in a
calculation. Cardinal has no published GMR in v2, so this selection emits an
outer-radius estimate warning; verify it for engineering use.