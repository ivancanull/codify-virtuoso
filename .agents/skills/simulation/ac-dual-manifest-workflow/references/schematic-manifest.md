# AC-DUAL Schematic Manifest

Use a placed `manifest_level: schematic` manifest, preserving the repository's
schema for the named project. Include explicit OA identity, DUT instance,
sources, bias network, DC blocks/chokes, loads, grounds, nets, placements,
reference planes, variables, and status.

The DUT instance must carry literal library/cell/view, exact terminal map, and
`spectre_term_order` from symbol/readback evidence. Input and output AC sources
must be separate instances with explicit plus/minus nets, DC value, AC variable,
phase, and placement. Preserve every passive that affects a reference plane.

Every terminal-to-net binding must appear in the net contract; every instance
and top-level port needs placement when using the Codify renderer. Use
`{"variable": "NAME"}` for variable-dependent values and declare units and
nominals in the paired Maestro manifest or research contract.

For an existing cell, capture `saved_oa_readback.path`,
`saved_schematic_sha256`, and capture level before authoring related setup. For
a new cell, mark the manifest planned until `schCheck`, `dbSave`, saved-OA
readback, and exported-netlist connectivity pass. Do not guess PDK terminals or
CDF parameters; put missing facts in `unresolved` and stop before live OA work.
