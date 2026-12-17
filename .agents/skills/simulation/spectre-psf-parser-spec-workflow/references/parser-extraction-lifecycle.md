# Parser Extraction Lifecycle

## Inputs And Ownership

Every parser accepts the same interface:

```text
--source-manifest SOURCE_MANIFEST
--psf-root PSF_ROOT
--spec SPEC
--output-dir OUTPUT_DIR
```

The design project or task owns `SPEC`; Codify owns the parser implementation.
`SOURCE_MANIFEST` and `PSF_ROOT` must identify one explicit retained raw run.
Use only PSF-ASCII data decoded through `virtuoso_bridge`.

Before invoking any parser, require:

- a completed source manifest and completed source test;
- the exact test `raw_psf` path equal to `PSF_ROOT`;
- every spec-declared raw file listed in the test's `required_raw_files`;
- an output directory that does not exist.

The SP and HB parsers enforce these source/test/path/file gates internally. The
current DC and AC-transfer parsers record the source-manifest identity but rely
on the calling task to enforce those gates. Apply the same preflight to all four
parsers; do not treat this implementation difference as weaker evidence policy.

## Invocation

Select exactly one command:

```bash
python scripts/spectre/parse_dc_psf.py \
  --source-manifest "$source_manifest" \
  --psf-root "$psf_root" \
  --spec "$spec" \
  --output-dir "$output_dir"
```

Replace only the command name for the other products:

```text
parse_ac_transfer_psf.py
parse_sp_psf.py
parse_hb_psf.py
```

Do not retry into the same directory. Allocate a new explicit extraction
identity for every attempt.

## Evidence And Failure

On success, `manifest.json` records exact source/spec/raw paths and SHA-256
identities plus the Codify parser, CLI, Bridge PSF helper, and decoder
identities. It also records formulas, units or signal metadata, counts,
limitations, and the scientific product identity.

After the output directory is created, a validation or decoding error retains
a failed `manifest.json`, returns a nonzero CLI status, and removes the partial
scientific product. If the requested output directory already exists, the
parser refuses before creating or changing evidence.
