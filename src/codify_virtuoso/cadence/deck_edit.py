"""Exact text edits of one exported Spectre deck.

Every edit names its target and must match exactly once; a deck in which the
target is absent or ambiguous is refused rather than silently left alone. The
deck is handled as text, so a diff against a Maestro-made deck shows only the
intended change, which is how a new edit class is validated the first time.

A deck is read as logical statements: a line continues the previous statement
when that line ended with a backslash or when it starts with ``+``. Statements
inside ``subckt ... ends`` blocks carry that subcircuit's name, so an instance
inside a subcircuit is addressed by subcircuit and instance name.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any


EDIT_KINDS = ("corner", "parameters", "statement", "replace_statement", "subckt", "insert", "text")
_ASSIGNMENT = r"(?<![A-Za-z0-9_]){name}=([^\s\\]+)"


@dataclass(frozen=True)
class Statement:
    start: int
    end: int
    first_token: str
    subckt: str | None
    text: str


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def statements(text: str) -> list[Statement]:
    """Split a deck into logical statements with their enclosing subcircuit."""
    out: list[Statement] = []
    stack: list[str] = []
    position = 0
    current_start, current_lines, continued = 0, [], False
    lines = text.splitlines(keepends=True)

    def close() -> None:
        body = "".join(current_lines)
        tokens = body.split()
        first = tokens[0] if tokens else ""
        subckt = stack[-1] if stack else None
        if first == "ends":
            if not stack:
                raise ValueError("ends without an open subckt at offset {}".format(current_start))
            stack.pop()
            subckt = stack[-1] if stack else None
        out.append(Statement(current_start, current_start + len(body), first, subckt, body))
        if first == "subckt":
            if len(tokens) < 2:
                raise ValueError("subckt statement without a name at offset {}".format(current_start))
            stack.append(tokens[1])

    for line in lines:
        starts_continuation = line.startswith("+")
        if current_lines and not (continued or starts_continuation):
            close()
            current_start, current_lines = position, []
        if not current_lines:
            current_start = position
        current_lines.append(line)
        continued = bool(re.search(r"\\\s*$", line))
        position += len(line)
    if current_lines:
        close()
    if stack:
        raise ValueError("unterminated subckt block(s): {}".format(", ".join(stack)))
    return out


def find_statement(text: str, first_token: str, *, subckt: str | None = None, contains: str | None = None) -> Statement:
    """The one statement starting with `first_token` in the given scope (top level when `subckt` is None)."""
    found = [item for item in statements(text)
             if item.first_token == first_token and item.subckt == subckt and (contains is None or contains in item.text)]
    if len(found) != 1:
        scope = "subckt {}".format(subckt) if subckt else "top level"
        detail = " containing {!r}".format(contains) if contains else ""
        raise ValueError("expected exactly one statement '{}' at {}{}; found {}".format(first_token, scope, detail, len(found)))
    return found[0]


def _set_values(statement: str, values: dict[str, str]) -> str:
    for name, value in values.items():
        pattern = re.compile(_ASSIGNMENT.format(name=re.escape(name)))
        count = len(pattern.findall(statement))
        if count != 1:
            raise ValueError("assignment {}= appears {} times in statement {!r}".format(name, count, statement.split()[0]))
        statement = pattern.sub(lambda match: "{}={}".format(name, value), statement, count=1)
    return statement


def _replace_span(text: str, statement: Statement, new_text: str) -> str:
    return text[:statement.start] + new_text + text[statement.end:]


def set_statement_values(text: str, first_token: str, values: dict[str, str], *, subckt: str | None = None,
                         contains: str | None = None) -> str:
    """Rewrite `name=value` assignments on one statement; each name must appear exactly once there."""
    statement = find_statement(text, first_token, subckt=subckt, contains=contains)
    return _replace_span(text, statement, _set_values(statement.text, {k: str(v) for k, v in values.items()}))


def set_parameters(text: str, values: dict[str, str]) -> str:
    """Rewrite design variables on the top-level `parameters` statements.

    A deck may carry several top-level `parameters` statements (a testbench's own plus a fixture's); each variable
    must be declared on exactly one of them, and that statement is the one edited. Subcircuit-level statements are
    never touched.
    """
    for name, value in values.items():
        pattern = re.compile(_ASSIGNMENT.format(name=re.escape(name)))
        owners = [s for s in statements(text) if s.first_token == "parameters" and s.subckt is None and pattern.search(s.text)]
        if len(owners) != 1:
            raise ValueError("variable {} is declared on {} top-level parameters statements; expected exactly one".format(name, len(owners)))
        text = _replace_span(text, owners[0], _set_values(owners[0].text, {name: str(value)}))
    return text


def replace_statement(text: str, first_token: str, new_text: str, *, subckt: str | None = None,
                      contains: str | None = None) -> str:
    """Replace one whole statement; `new_text` must end with a newline."""
    if not new_text.endswith("\n"):
        raise ValueError("replacement statement must end with a newline")
    statement = find_statement(text, first_token, subckt=subckt, contains=contains)
    return _replace_span(text, statement, new_text)


def replace_subckt(text: str, name: str, new_text: str) -> str:
    """Replace one `subckt NAME ... ends NAME` block with `new_text` (which must declare the same name)."""
    items = statements(text)
    opens = [i for i, item in enumerate(items) if item.first_token == "subckt" and item.text.split()[1] == name]
    if len(opens) != 1:
        raise ValueError("expected exactly one subckt {}; found {}".format(name, len(opens)))
    start = items[opens[0]]
    # The closing `ends` carries the scope outside the block, the same scope as the opening statement.
    close = next((item for item in items[opens[0] + 1:] if item.first_token == "ends" and item.subckt == start.subckt
                  and item.text.split()[1:2] in ([name], [])), None)
    if close is None:
        raise ValueError("subckt {} has no matching ends".format(name))
    tokens = new_text.split()
    if tokens[:2] != ["subckt", name] or not new_text.endswith("\n"):
        raise ValueError("replacement must start with 'subckt {}' and end with a newline".format(name))
    return text[:start.start] + new_text + text[close.end:]


def insert_statements(text: str, new_text: str, *, subckt: str | None = None) -> str:
    """Add statements at the end of one subcircuit (just before its `ends`), or at the end of the deck when `subckt`
    is None. Nothing existing is changed, so a diff shows only the added lines."""
    if not new_text.endswith("\n"):
        raise ValueError("inserted statements must end with a newline")
    if subckt is None:
        return text + ("" if text.endswith("\n") else "\n") + new_text
    items = statements(text)
    opens = [i for i, item in enumerate(items) if item.first_token == "subckt" and item.text.split()[1] == subckt]
    if len(opens) != 1:
        raise ValueError("expected exactly one subckt {}; found {}".format(subckt, len(opens)))
    start = items[opens[0]]
    close = next((item for item in items[opens[0] + 1:] if item.first_token == "ends" and item.subckt == start.subckt
                  and item.text.split()[1:2] in ([subckt], [])), None)
    if close is None:
        raise ValueError("subckt {} has no matching ends".format(subckt))
    return text[:close.start] + new_text + text[close.start:]


def replace_text(text: str, old: str, new: str) -> str:
    """Exactly-once substring replacement, the escape hatch for edits without a statement form."""
    count = text.count(old)
    if count != 1:
        raise ValueError("text {!r} appears {} times; an edit must match exactly once".format(old, count))
    return text.replace(old, new)


def apply_corner(text: str, *, section: str, temperature: float | int, model_library: str | None = None) -> str:
    """The three edits that turn a nominal deck into a model/temperature corner, exactly as Maestro writes one.

    The model include's `section=`, `temperature=` on the top-level parameters statement, and `temp=` in
    simulatorOptions. `tnom` is left alone: it is a model property, not a corner. Without `model_library`, the
    one model include that already selects a `section=` is changed.
    """
    text = set_statement_values(text, "include", {"section": section}, contains=model_library or "section=")
    text = set_parameters(text, {"temperature": str(temperature)})
    return set_statement_values(text, "simulatorOptions", {"temp": str(temperature)})


def _exact(edit: dict[str, Any], required: set[str], optional: set[str] = frozenset()) -> None:
    keys = set(edit) - {"kind"}
    if not required <= keys or not keys <= required | optional:
        raise ValueError("edit {} takes {} (optional {}); got {}".format(
            edit.get("kind"), sorted(required), sorted(optional), sorted(keys)))


def apply_edit(text: str, edit: dict[str, Any]) -> str:
    """Apply one declared edit (see EDIT_KINDS); unknown kinds and stray fields are refused."""
    kind = edit.get("kind")
    if kind == "corner":
        _exact(edit, {"section", "temperature"}, {"model_library"})
        return apply_corner(text, **{k: v for k, v in edit.items() if k != "kind"})
    if kind == "parameters":
        _exact(edit, {"values"})
        return set_parameters(text, edit["values"])
    if kind == "statement":
        _exact(edit, {"first_token", "values"}, {"subckt", "contains"})
        return set_statement_values(text, edit["first_token"], edit["values"], subckt=edit.get("subckt"), contains=edit.get("contains"))
    if kind == "replace_statement":
        _exact(edit, {"first_token", "text"}, {"subckt", "contains"})
        return replace_statement(text, edit["first_token"], edit["text"], subckt=edit.get("subckt"), contains=edit.get("contains"))
    if kind == "subckt":
        _exact(edit, {"name", "text"})
        return replace_subckt(text, edit["name"], edit["text"])
    if kind == "insert":
        _exact(edit, {"text"}, {"subckt"})
        return insert_statements(text, edit["text"], subckt=edit.get("subckt"))
    if kind == "text":
        _exact(edit, {"old", "new"})
        return replace_text(text, edit["old"], edit["new"])
    raise ValueError("unknown edit kind {!r}; known: {}".format(kind, ", ".join(EDIT_KINDS)))


def apply_edits(text: str, edits: list[dict[str, Any]]) -> str:
    for edit in edits:
        text = apply_edit(text, edit)
    return text
