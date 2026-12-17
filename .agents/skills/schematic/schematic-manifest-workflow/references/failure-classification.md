# Failure Classification

Never overwrite a failed OA target, input snapshot, raw run, or evidence
record. Compare the immutable manifest, saved OA, independent tool output, and
documented command contract before assigning a cause.

- `manifest_error`: the renderer obeyed its contract but the manifest requested
  an invalid or unsupported design fact. Preserve it in the manifest-debug
  corpus with expected-versus-observed facts, diagnosis, uncertainty, and the
  minimum successor change.
- `implementation_error`: a script, parser, command, integration, interrupted
  run, or evidence-publication path failed despite a valid manifest. Preserve
  enough output to reproduce it, fix the owning implementation, and add the
  closest focused regression test.
- `unclassified`: evidence cannot distinguish the competing hypotheses yet.
  Record those hypotheses and gather a fresh diagnostic; do not label the
  manifest invalid.

Create a successor manifest only after recording the diagnosis. Use a new OA
target and run identity for every reproduction. Diagnostic commands are not
normal render stages and cannot repair or overwrite prior evidence.
