---
name: workspace-bootstrap
description: Create authorized tracked workspace configuration, validate it, and run a safe Bridge connection gate.
---

# Workspace Bootstrap

Assume `virtuoso-bridge` and Codify are installed in one Python 3.12 virtual
environment, so the `codify` command is on `PATH`. Do not install, upgrade, or
initialize Bridge.

## One descriptor

A design workspace has exactly one configuration file, `config/project.toml`.
Every `codify` command reads it (found from `--workspace`, `CODIFY_WORKSPACE`,
or the first `config/project.toml` above the current directory).

## Authorized Configuration

When the user authorizes workspace setup, write it with `codify workspace init`
from explicit facts only:

```bash
codify workspace init /absolute/path/to/workspace \
  --library <library-name> --profile <bridge-profile> \
  --oa-root /absolute/path/to/oa/library \
  --run-root /absolute/path/to/runs \
  [--raw-run-root /absolute/path/to/runs/raw] \
  [--maestro-results-root /absolute/path/to/simulation] \
  --bridge-env /absolute/path/to/private/bridge.env      # or: --bridge-env-source <existing env>
```

`--plan` prints the file without writing it. The command refuses to overwrite
an existing `config/project.toml` or private env, requires absolute paths and an
existing OA root, creates `designs/` and `evidence/`, and never prints env
contents. `--bridge-env-source` copies an existing env to `private/bridge.env`
with mode `0600`.

`init` fills only the workspace identity. **The PDK-specific values stay blank
(`""`) for the user to fill**: `[technology]` logical and installed library,
`[spectre]` C-shell variable, PDK runtime fragment, model root and BEOL stack,
`[maestro] psf_bin`, `[signoff] calibre_cellmap` (PEX), and the commented `[emx]`
table (with `strmout`, `layermap`, `objectmap` for `codify emx gds`). Never guess
them; ask. Only `[technology]` and `[spectre]` block every command; the others
block only the commands that use them.

Keep Bridge credentials only in the private env. The tracked configuration holds
explicit paths, library and profile names, never credentials.

## Check

```bash
codify workspace check            # machine, configuration, then the read-only Bridge gate
codify workspace check --offline  # without the Bridge gate
```

While PDK fields are blank, the check reports `blocked` with the list under
`pdk_blank`, still checks the machine, and still runs the Bridge gate from the
workspace identity. Every other command refuses until the fields are filled.
The gate resolves the profile, sends the harmless `1+2` SKILL probe, and
requires a live window. It never starts, restarts, stops, or registers a
Bridge/Cadence process.

To plan a separately authorized Bridge lifecycle action from the same file:

```bash
python3.12 scripts/workspace/configure_bridge_environment.py \
  --action status --config /absolute/path/to/workspace/config/project.toml
```

Add `--apply` only to execute the native Bridge command. Workspace setup does not
create OA libraries, capture inventories, write Cadence startup files, or run
design operations. Commands that start a run need the library inventory named
by `[inventory]` (capture it with `scripts/read/capture_library_inventory.py`).
