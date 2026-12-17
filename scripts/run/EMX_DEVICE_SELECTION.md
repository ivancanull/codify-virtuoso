# Choosing an EMX device type

Read this before calling `fit_emx_model` or `generate_emx_model_views` in
`codify_virtuoso.cadence.emx_model`. The allowed native names and ModelGen
mappings are in `cadence/emx_catalog.py`, captured from EMX 2024.1.0 (9f2bbeb).
This is an EMX software catalog, independent of the PDK process stack. The
model API validates against this fixed catalog; no inventory command is needed.

## Agent selection procedure

1. Read the exact saved layout, source schematic/symbol terminals, and extraction
   port definition. Identify the circuit structure, separate conductor branches,
   ordered signal ports, and reference ground. Preserve evidence of this reading.
2. Choose the physical family using connectivity and intended function, not the
   cell name or port count. A four-port object might be a transformer, two wires,
   or a differential transmission line. They need different models.
3. Establish taps, shields, excitation, and symmetry using the rules below.
   If those facts are missing, ask for the missing fact or read more evidence.
   Do not silently select the first model with a matching number of pins.
4. Use the exact native EMX name in `device_type`. The API derives the ModelGen
   topology. Never pass `inductor`, `xline`, or another CLI topology as a native name.
5. Write a short selection reason in the owning experiment record: structure,
   terminal roles/order, excitation, symmetry assumption, chosen device type,
   and why relevant alternatives do not apply. Do this before execution.
6. Declare extraction start/stop/step in Hz, then the fit band in Hz. Fitting an
   existing Touchstone file does not create a new frequency sweep. Confirm the
   actual extracted data covers the requested fit band. Specify mesh separately.
7. Inspect the fit against the extracted response, including required common-mode
   behavior. A valid type and successful fit command do not establish accuracy.

## Structural choices

| Evidence | Selection guidance |
| --- | --- |
| One two-terminal inductive winding | Single-ended or differential inductor, according to the intended excitation and reference. Both native types have two signal ports and map to `inductor`; pin count cannot distinguish them. |
| Accessible winding center tap | Tapped inductor; preserve the tap as a signal port. Choose common-mode fitting when common-mode response is required; differential-only fitting does not qualify it. |
| Explicit separate shield terminal | Shield variant, with its extra port represented explicitly in the extraction. A grounded metal plane alone is not evidence for an extra shield port. |
| A need for a more detailed distributed inductor fit | Consider a 3-section model and compare fit error. Do not infer the section count from the number of drawn bends. |
| Capacitive structure | MiM only when the actual stack is metal–insulator–metal. For other capacitors, establish symmetric/asymmetric structure and single-ended/differential use. A PDK device name alone is insufficient. |
| Coupled primary and secondary windings | Transformer; choose the primary/secondary tap combination matching the accessible ports. Add shield or symmetry assumptions only with explicit evidence. Choose common-mode fitting if that response matters. |
| T-shaped coupled inductive structure | Tcoil; choose simple/complex fit from the required response and fit adequacy, or shield variant for an explicit shield terminal. |
| Distributed propagation along a line | Transmission line, or coupled differential line, according to structure and use. Do not treat every metal trace as a transmission line. |
| Two, three, or four coupled routing conductors | Two/Three/Four wires interconnect family. Each conductor has endpoint ports; preserve endpoint order. |
| General multiport data, unknown suitable lumped topology, or bus/reference arrangements unsupported by the native fitted symbols | N-port data representation. This is not a ModelGen fit type; the current fitted-model API refuses it. Do not invent a lumped topology to bypass that refusal. |

For fitted native devices, the catalog's `num_ports` excludes the one reference
ground. A grounded explicit shield is still a modeled device port when that
family requires one; do not omit it just because it is ultimately grounded.
The API checks counts, unique pin names, and disjoint signal/reference names.
It cannot infer whether the physical topology or excitation actually justifies
the requested type. That remains the agent's evidence-bound selection step.

## Example

The simulation schematic has the fixed name `schematic_sim`, and the parent
interface uses `symbol`. Keep the selected layout identity and extraction run
in the owning registry and run manifest, rather than in the simulation view name.
The initial generation API refuses existing targets; an update requires explicit
before/after readback and a separately authorized replacement procedure. Do not
create a different simulation view name to bypass that refusal.

A and B are the endpoints of one Lc winding; GND is the reference for a two-port
single-ended extraction. With no separately extracted shield terminal, choose
`Single-ended inductor`, signal order `(A, B)`, and reference `(GND,)`. This is
an example grounded in those facts, not a universal default for every inductor.
If the intended use is differential, reconsider the native device choice even
though the number of ports and ModelGen topology are identical.

Use `DEVICE_TYPES` to enumerate allowed native names and `get_device_type(name)`
to inspect its native menu path, expected count, and ModelGen mapping. This
catalog restricts the script to known native selections; it does not claim that
every catalog member has been electrically qualified by Codify.
