"""`codify <group> <verb>`: the one command line over the Codify library.

Every command prints exactly one JSON object on stdout and exits non-zero on failure. Commands that
change OA or write runs do so by default; `--plan` prints what would be read, written and run.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Callable, Sequence

from ..operations import OperationFailed
from ..workspace.project import Workspace, WorkspaceNotFound
from . import ask, deck, emx, layout, library, maestro, netlist, oa, pex, schematic, signoff, spectre, view, workspace


GROUPS = (ask, deck, emx, layout, library, maestro, netlist, oa, pex, schematic, signoff, spectre, view, workspace)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--workspace", default=argparse.SUPPRESS,
                        help="workspace root or its config/project.toml (default: $CODIFY_WORKSPACE, then search upward)")
    parser = argparse.ArgumentParser(prog="codify", description=__doc__, parents=[common],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    groups = parser.add_subparsers(dest="group", required=True, metavar="GROUP")
    for module in GROUPS:
        module.register(groups, common)
    listing = groups.add_parser("commands", help="list every command with its arguments", parents=[common])
    listing.add_argument("--json", action="store_true", help="machine-readable catalog")
    listing.set_defaults(handler=_commands, needs_workspace=False)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Callable = args.handler
    command = " ".join(filter(None, (args.group, getattr(args, "verb", None))))
    ws = None
    try:
        if args.needs_workspace == "optional":
            ws = _optional_workspace(getattr(args, "workspace", None))
        elif args.needs_workspace:
            ws = Workspace.discover(getattr(args, "workspace", None))
        result, code = handler(args, parser) if args.needs_workspace is False else handler(args, ws)
    except OperationFailed as failure:
        result, code = failure.summary, 1
    except Exception as error:   # every failure is reported as JSON, never as a bare traceback
        result = {"status": "failed", "stage": "preflight" if ws is None and args.needs_workspace else "command",
                  "error": f"{type(error).__name__}: {error}"}
        code = 1
    if isinstance(result, str):   # human-readable command listing
        print(result)
        return code
    output = {"command": command, **result}
    if ws is not None:
        output["workspace"] = ws.identity()
    print(json.dumps(output, indent=2, sort_keys=True, default=str))
    return code


def _optional_workspace(explicit):
    """A workspace when one is named or found; None on a machine that has none yet."""
    try:
        return Workspace.discover(explicit)
    except WorkspaceNotFound:
        if explicit is not None:
            raise
        return None


def _commands(args: argparse.Namespace, parser: argparse.ArgumentParser):
    catalog = catalog_of(parser)
    if args.json:
        return {"status": "ok", "commands": catalog}, 0
    width = max(len(item["command"]) for item in catalog)
    return "\n".join(f"codify {item['command']:<{width}}  {item['help']}" for item in catalog), 0


def catalog_of(parser: argparse.ArgumentParser) -> list[dict[str, object]]:
    """Every leaf command with its positional and optional arguments."""
    catalog: list[dict[str, object]] = []

    def walk(node: argparse.ArgumentParser, path: list[str], help_text: str) -> None:
        children = [action for action in node._actions if isinstance(action, argparse._SubParsersAction)]
        if not children:
            catalog.append({"command": " ".join(path), "help": help_text, "arguments": _arguments(node)})
            return
        helps = {choice.dest: choice.help for choice in children[0]._choices_actions}
        for name, child in children[0].choices.items():
            walk(child, [*path, name], helps.get(name) or "")

    walk(parser, [], "")
    return catalog


def _arguments(node: argparse.ArgumentParser) -> list[dict[str, object]]:
    out = []
    for action in node._actions:
        if isinstance(action, argparse._HelpAction) or action.dest == "workspace":
            continue
        out.append({
            "name": action.dest,
            "flags": list(action.option_strings),
            "positional": not action.option_strings,
            "required": bool(action.required) or not action.option_strings,
            "takes_value": action.nargs != 0,
            "repeatable": isinstance(action, argparse._AppendAction),
            "default": None if action.default in (None, argparse.SUPPRESS, False) else action.default,
            "choices": list(action.choices) if action.choices else None,
            "help": action.help,
        })
    return out


if __name__ == "__main__":
    sys.exit(main())
