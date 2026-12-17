---
name: spectre-psf-parser-spec-workflow
description: Author strict DC, measured AC-transfer, native two-port SP, or metric-neutral HB extraction specs and parse one explicit completed Spectre PSF-ASCII result without losing provenance or failed evidence.
---

# Spectre PSF Parser-Spec Workflow

Use this skill after a named standalone Spectre run has produced retained raw
PSF-ASCII evidence. It owns parser-spec authoring and one explicit extraction;
it does not run Spectre, define circuit acceptance criteria, or derive
experiment-specific metrics.

1. Identify the exact completed source manifest, named test when the spec
   supports one, PSF root, and required raw result files. Never select evidence
   through `latest`, modification time, or an unbound glob.
2. Inspect the exact raw files and use their exposed keys. Do not infer PSF keys
   from schematic labels, output names, or another run.
3. Write the strict version `0.1` task-owned spec for the required parser:
   [DC scalars](references/dc-parser-spec.md),
   [measured AC transfer](references/ac-transfer-parser-spec.md),
   [native two-port SP](references/sp-parser-spec.md), or
   [metric-neutral HB spectra](references/hb-parser-spec.md).
4. Read [the shared extraction lifecycle](references/parser-extraction-lifecycle.md),
   then invoke the matching `scripts/spectre/parse_*_psf.py` command with the
   explicit source manifest, PSF root, spec, and a new output directory.
5. Accept a result only when the retained extraction `manifest.json` says
   `completed` and binds the expected spec, source, raw, parser, and decoder
   hashes. Preserve a failed manifest and do not synthesize a missing product.

Use `standalone-spectre-manifest-workflow` to author or run the raw campaign.
Keep THD, swing, bandwidth, stability, and other scientific interpretation in
the owning task after generic extraction.
