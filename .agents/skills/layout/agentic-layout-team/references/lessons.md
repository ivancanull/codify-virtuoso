# Seed lessons

From an earlier gain-stage layout co-design task, before this skill existed. Each is a candidate check; none is
adopted until it is replayed on its defect commit.

| # | What happened | Candidate check |
| --- | --- | --- |
| S1 | Parent ground contacts bypassed a PEX module's declared ground plane; a stack moved straight to GND could short a signal layer. | Before integration: every physical cut of a module against the parent's shapes, per net. |
| S2 | Simulator completion and scalar metrics hid a numerical defect (an SP result asymmetric between P and N and well below HB). | Validity gate: P/N symmetry and SP vs HB before any attribution. |
| S3 | A clean canvas was not buildable: same-layer different-net overlap was the only check, PCell footprints were matched by size ignoring flags, ring contacts fell back to the PDK default; Calibre found many DRC errors. | Every PCell carries all parameters its footprint was captured with; device spacing to neighbours checked in vdraw. |
| S4 | Fixing one rule created another (tiles moved into a new gap broke same-net M1 spacing; landings broke M2 spacing to VCC). | Keep-outs computed from the actual neighbour edge plus the rule, re-checked after every move. |
| S5 | A GND pin placement cost a large share of the tail current; found by DC simulation, then located by short tests. | Pin layer and side vs partner (interface rules); substitution test pattern for any DC loss. |
| S6 | Views were deleted or rebuilt in place without history; a derived extraction view silently outlived the layout it came from. | Version = git commit; manifest hash marks stale derived data. |
| S7 | The loop stopped: decisions stayed in chat, the status table went stale. | A round closes only with verdict.md; README parent commit updated by the coordinator. |
