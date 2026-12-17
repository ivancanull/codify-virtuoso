"""Read the symbol interface and base-cell CDF of one OA device."""

from __future__ import annotations

import re
from typing import Any


# Library names are string arguments to ddGetObj and may validly begin with a
# digit (for example, a library named 1PDKLIB).
IDENTIFIER = re.compile(r"^[A-Za-z0-9_]+$")


def require_identifier(value: str, field: str) -> str:
    """Allow OA names that can be safely embedded in the narrow SKILL query."""
    if not IDENTIFIER.fullmatch(value):
        raise ValueError(f"{field} must be an OA identifier")
    return value


def cdf_read_skill(library: str, cell: str) -> str:
    """Return a side-effect-free CDF query, including the explicit no-CDF case."""
    library = require_identifier(library, "library")
    cell = require_identifier(cell, "cell")
    return f'''let((cdf spectre)
  cdf = cdfGetBaseCellCDF(ddGetObj("{library}" "{cell}"))
  if(!cdf then
    list(list() list() list() list() list() list())
    else
      spectre = getq(cdf~>simInfo spectre)
      list(
        cdf~>parameters~>name
        cdf~>parameters~>defValue
        cdf~>parameters~>type
        cdf~>parameters~>editable
        if(spectre list(getq(spectre termOrder)) nil)
        if(spectre list(getq(spectre instParameters)) nil))))'''


def parse_cdf_output(raw: str) -> dict[str, object]:
    """Decode the fixed six-field CDF response without guessing its contents."""
    from virtuoso_bridge.virtuoso.skill_output import parse_sexpr

    parsed = parse_sexpr(raw)
    if not isinstance(parsed, list) or len(parsed) != 6:
        raise ValueError("CDF response must contain six lists")
    names, defaults, types, editable, term_order, instance_parameters = parsed
    fields = tuple([] if field is None else field for field in (names, defaults, types, editable))
    names, defaults, types, editable = fields
    if any(not isinstance(field, list) for field in fields):
        raise ValueError("CDF parameter fields must be lists")
    if len({len(field) for field in fields}) != 1:
        raise ValueError("CDF parameter field lengths differ")
    return {
        "parameters": [
            {"name": str(name), "default": default, "type": str(kind), "editable": value if isinstance(value, bool) else None}
            for name, default, kind, value in zip(names, defaults, types, editable)
        ],
        "spectre": {
            "term_order": [str(item) for item in term_order[0]] if isinstance(term_order, list) and len(term_order) == 1 and isinstance(term_order[0], list) else [],
            "instance_parameters": [str(item) for item in instance_parameters[0]] if isinstance(instance_parameters, list) and len(instance_parameters) == 1 and isinstance(instance_parameters[0], list) else [],
        },
    }


def read_device(client: Any, library: str, cell: str, view: str) -> dict[str, object]:
    """Read one named symbol and its CDF; neither operation writes OA state."""
    terminals = client.symbol.read_ports(library, cell, view=view)
    result = client.execute_skill(cdf_read_skill(library, cell), timeout=30)
    if result.errors:
        raise RuntimeError(f"CDF read failed for {library}/{cell}: {result.errors}")
    return {
        "source": {"library": library, "cell": cell, "view": view},
        "symbol": {
            "terminals": terminals.get("terms", []),
            "selection_boxes": terminals.get("selectionBoxes", []),
        },
        "cdf": parse_cdf_output(str(result.output or "")),
    }
