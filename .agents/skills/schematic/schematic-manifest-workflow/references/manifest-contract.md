# Netlist Manifest Contract

Read this file together with [manifest authoring](manifest-authoring.md) and
`src/codify_virtuoso/manifest_contract.py` before proposing a manifest.

- Set `schema_version` to `"0.2"` and `manifest_level` to `"netlist"`.
- Include `ports` and `nets` as objects and `instances` as a list.
- Do not include `placement` or `orientation` on any instance or port.
- For every top-level port, the port name must exactly equal its bound net
  name. For example, `"vout": {"net": "vout"}` is valid; a pin called
  `VOUT` bound to `vout` is not.
- Keep design facts that the description omits in `assumptions` or
  `unresolved`; do not hide them in the candidate manifest.
- A proposal is not a validated manifest. A requested saved manifest must pass
  `scripts/manifest/validate_netlist_manifest.py` before placement or a Virtuoso action.
