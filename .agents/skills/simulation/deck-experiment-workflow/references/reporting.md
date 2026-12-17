# Reporting

Markdown and figures by default, in the task's curated folder; an HTML page
only when the project asks for a report (then through the project's own
report skill). The record is for a reader who was not there: identity first,
then numbers, then interpretation.

## The curated record

One JSON file per experiment readout, written by the task's analysis script,
holding:

- the run root, the source decks with their SHA-256 (from the run manifest),
  the run status, and whether this is a re-read of an existing run;
- per case: every edit as declared, every resolved variable (`parameters`:
  corner, temperature, the swept value in its unit, anything fixed that a
  reader would otherwise assume), the contract values, `missing` tests and
  any readout error, and the raw case folder;
- the processing code's SHA-256.

Every number in a table traces to a case folder on disk through this record.
Keep every evaluated case, including failed ones; a search's curated record
is append-only.

## The Markdown table

- The first line names the run, the source deck identity and the edits the
  cases share, with units and test conditions (corner, temperature, frequency,
  drive) stated once.
- One row per case; columns are the contract values the experiment is about,
  plus a violations or status column. When a reference exists (the frozen
  design, a Maestro run of the same condition), show `**deck** / reference` in
  each cell rather than a second table.
- A lower bound from an incomplete HB sweep is printed with `>`; a missing
  test prints `-` and the status column says which test is missing.
- Rank or pick only by the project's rule (all specs with their margins, the
  weakest margin first); never by one metric unless the user named it.

## Figures

- After any S-parameter run, overlay all cases on the project's standard
  panel layout (for a differential amplifier: Sdd11, Sdd12, Sdd21, Sdd22 in a
  2 x 2 grid over the project's band; no common-mode or cross-mode panels).
- For a swept knob, plot each metric against the knob with one curve per
  corner; mark the project's limits as horizontal lines.
- For a power sweep, use that run's own drive grid on the x axis.
- Title with the design identity and condition; legend entries are case
  names as in the table. Save PNG at 150 dpi beside the table and link it
  from the Markdown.

## Project notes

Each project keeps its own conventions on top of these (which panels, which
limits, which reference). The task README records what was run, what was
found and what remains, in that order, with links to the curated files.
