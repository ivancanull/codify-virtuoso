# PDK Runtime Discovery

Use this procedure before the first standalone Spectre campaign for a PDK, a
new PDK release, or a changed metal stack. The goal is a project-owned runtime
contract, not a copy of vendor setup or model content.

1. Read the immutable vendor launcher and the PDK release/model metadata. Find
   the variables it establishes before its final simulator or Virtuoso launch.
   Never source a launcher that ends with `exec virtuoso`, another GUI command,
   or any long-lived program.
2. Record only non-secret facts in project configuration: PDK identity and
   release, PDK root, selected stack, required stack setup file, model-root
   intent, and selected Spectre executable/version. Do not copy protected
   models, OA data, licenses, or private Bridge variables.
3. Create a tracked, sourceable project C-shell fragment containing the
   non-launching PDK definitions and a readable stack-specific setup-file
   check. It must set every PDK variable the standalone netlist/model read-in
   requires, including model-path variables when the PDK expects them. It must
   not change directories, launch Virtuoso, or run Spectre.
4. Configure the fragment as `spectre.pdk_runtime_csh`, relative to the project
   workspace when appropriate. The generic runner validates and hashes it,
   sources the configured Cadence base C-shell first, then sources this
   fragment immediately before `spectre`.
5. Retain the fragment path and SHA-256 in the parent and child raw manifests.
   This is the runtime provenance needed to compare standalone execution with
   compatible Maestro evidence.

Maestro corners, model sections, analyses, design variables, and simulator
options remain saved-Maestro/deck facts. The runtime fragment is only the
pre-launch operating environment shared by standalone Spectre jobs.
