# Candidate checks for layout review

Select checks that apply to the project and its declared interfaces.

| Question | Offline evidence | Follow-up when needed |
| --- | --- | --- |
| Does the candidate preserve its interfaces? | Compare transformed pin locations, layers, nets and keep-outs with the parent. | Verify the assembled hierarchy after integration. |
| Are device footprints comparable? | Match the PCell master, parameters and orientation to the footprint source. | Refresh the inventory if the required variant is missing. |
| Did routing affect a neighboring net? | Check changed shapes, vias and adjacent conductors against declared constraints. | Use the project's signoff flow to establish DRC and LVS status. |
| Is the extraction current? | Compare the layout identity and hash with the extraction record. | Obtain matching evidence before interpreting the response. |
| Is the reported difference meaningful? | Verify matching excitation, reference planes, loading, grids and readout definitions. | Test a controlled substitution if the cause remains unclear. |

For a repeatable defect, preserve a minimal failing case and a valid control.
Document the expected diagnostic and the command that checks it. Keep real
project data in the consuming workspace.
