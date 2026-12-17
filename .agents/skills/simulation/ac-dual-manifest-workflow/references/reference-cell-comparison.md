# Reference-Cell Comparison

Two reference AC-DUAL fixtures share the following contract:

| Concern | Observed pattern | Rule for a new fixture |
|---|---|---|
| Topology | One DUT instance plus bias, ground, input/output AC sources, and loading/isolation passives | Preserve every element that affects the DUT reference plane. |
| Excitation | V4/input source and V5/output source are separate | Enable only one AC source per one-port test. |
| Tests | `dc_op`, `y_input`, `y_output` | Declare all three tests independently. |
| Outputs | Source terminal currents plus port voltages/currents | Use exact exported signal names, not schematic labels. |
| Extraction | Port admittance followed by R/C formulas | Verify polarity, voltage plane, frequency grid, and units. |
| Design-specific facts | DUT cell, terminals, values, bias, model, and hashes differ | Obtain each from explicit readback/catalog evidence; never copy defaults. |

The schematic manifest describes topology and reference planes. The Maestro
manifest describes test sequencing, analysis options, variables, outputs, and
measurement expressions. Creation manifests are not simulation evidence;
saved-OA and saved-Maestro readbacks are required before export or execution.
