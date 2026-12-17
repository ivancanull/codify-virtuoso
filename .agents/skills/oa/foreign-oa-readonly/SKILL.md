---
name: foreign-oa-readonly
description: Recover approximate topology from an explicitly authorized foreign-PDK OA library without loading its PDK, models, or CDF semantics.
---

# Foreign OA Read-Only

Use this workflow only to make a compact, non-executable topology record. It is
appropriate when a foreign OA library must be inspected while its PDK is
intentionally unavailable. It does not establish device meaning, model behavior,
technology/layer data, a netlist, or simulation validity.

## Preconditions and boundary

- Obtain explicit authorization for the source physical library. Treat it and
  its `cds.lib` as read-only.
- Use an already known-good base Cadence/Bridge installation. Do not install or
  upgrade Bridge, PDKs, or models.
- Read the source `cds.lib` only to find the physical library definition. Do
  not source its foreign-PDK `INCLUDE` statements or set foreign-PDK variables.
- Use a fresh temporary directory outside both repositories and the source OA,
  a separate bridge profile and port, a separate Cadence log, and an isolated
  working directory. Do not reuse a normal project session.
- Use a unique alias, never the source logical name. This is necessary because
  identical logical names can resolve to different PDK/version paths.

## Procedure (L2 readback only)

Set only non-secret placeholders in a shell; keep credentials in the user-owned
Bridge env file and never copy its contents into evidence or Git.

```bash
export BASE_LAUNCHER=/path/to/known-good-base-launcher.csh
export PROBE_DIR=/tmp/foreign_oa_probe_unique
export TARGET_LIB=/readonly/source/foreign_oa_library
export ALIAS=FOREIGN_OA_READONLY
export PROBE_ENV="$PROBE_DIR/bridge.env"
export BRIDGE_PYTHON=/path/to/known-good-bridge-python
mkdir -p "$PROBE_DIR"
```

Construct `$PROBE_DIR/cds.lib` with only established base Cadence/base-PDK
libraries plus the following line. Do not include the foreign PDK.

```text
DEFINE FOREIGN_OA_READONLY /readonly/source/foreign_oa_library
```

Start the base launcher from `$PROBE_DIR`, with a distinct replay/profile/port
and `-log "$PROBE_DIR/CDS.log"`. Verify the bridge's `status`, one simple CIW
probe such as `1+2`, and then prove the alias's exact path before reading:

```lisp
let((lib)
  lib=ddGetObj("FOREIGN_OA_READONLY")
  list(lib~>name lib~>readPath techGetTechLibName(lib)))
```

Stop if `readPath` is not exactly `$TARGET_LIB`, if a master/technology is
ambiguous, or if the view cannot open read-only. Do not compensate by loading
the foreign PDK. A reported technology binding is an OA fact, not evidence that
the technology was loaded.

With a profile-specific Codify TOML whose bridge env points to `$PROBE_ENV`,
capture a new evidence file (the command refuses overwrite):

```bash
"$BRIDGE_PYTHON" scripts/read/read_foreign_oa_schematic.py "$ALIAS" TARGET_CELL \
  "$PROBE_DIR/TARGET_CELL.json" \
  --expected-library-path "$TARGET_LIB" \
  --config /absolute/path/to/probe.toml
```

The exporter first calls `client.library.get()` and stops on path mismatch;
only then does it read the saved schematic topology. It never creates a
library, writes OA, binds technology, netlists, or simulates.

## Evidence and reporting

Record physical path, unique alias, cell/view, observed technology binding,
source hashes, bridge profile name, and `partial_readonly` status. Exclude
credentials, PDK/model content, raw OA data, and full foreign CDF dumps.
Preserve terminal labels and connectivity exactly as read, but mark unresolved:
foreign device terminal meaning/polarity, CDF values unavailable without the
PDK, models, tech layers, netlist behavior, and simulator results.

Do not delete the temporary directory or stop its bridge/Cadence processes
implicitly; cleanup needs the user's approval.
