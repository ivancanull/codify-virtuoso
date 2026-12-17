#!/usr/bin/env python3
"""Plan or explicitly apply a native virtuoso-bridge environment action."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src"))

from codify_virtuoso.workspace.bridge import (
    BridgePlan,
    apply_bridge_plan,
    plan_bridge_import,
    plan_configured_bridge_action,
)
from codify_virtuoso.config import load_workspace_identity


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("import", "start", "status"), required=True)
    parser.add_argument("--apply", action="store_true", help="run the planned action")
    parser.add_argument("--bridge-command", default="virtuoso-bridge")
    parser.add_argument("--config", type=Path, help="the workspace config/project.toml")
    parser.add_argument("--source-env", type=Path)
    parser.add_argument("--destination-env", type=Path)
    parser.add_argument("--bind-venv", action="store_true")
    args = parser.parse_args()

    try:
        plan = _build_plan(args)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as error:
        print(json.dumps({"status": "invalid", "error": str(error)}, sort_keys=True))
        return 2

    if not args.apply:
        print(json.dumps(_plan_record(plan), indent=2, sort_keys=True))
        return 0
    result = apply_bridge_plan(plan)
    print(
        json.dumps(
            {
                "action": result.action,
                "env_file": str(result.env_file) if result.env_file else None,
                "error": result.error,
                "profile": result.profile,
                "returncode": result.returncode,
                "status": "applied" if result.success else "failed",
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if result.success else result.returncode or 1


def _build_plan(args: argparse.Namespace) -> BridgePlan:
    if args.action == "import":
        if args.source_env is None or args.destination_env is None:
            raise ValueError("import requires --source-env and --destination-env")
        if args.config is not None or args.bind_venv:
            raise ValueError("import does not accept --config or --bind-venv")
        return plan_bridge_import(source_env=args.source_env, destination_env=args.destination_env)
    if args.config is None:
        raise ValueError(f"{args.action} requires --config")
    if args.source_env is not None or args.destination_env is not None:
        raise ValueError(f"{args.action} does not accept --source-env or --destination-env")
    binding = load_workspace_identity(args.config)   # identity only: works before the PDK fields are filled
    return plan_configured_bridge_action(
        bridge_command=args.bridge_command,
        action=args.action,
        env_file=binding.env_file,
        profile=binding.profile,
        bind_venv=args.bind_venv,
    )


def _plan_record(plan: BridgePlan) -> dict[str, object]:
    """Print a useful plan without exposing Bridge command output or env values."""
    return {
        "action": plan.action,
        "bridge_command": plan.argv[0] if plan.argv else None,
        "env_file": str(plan.env_file) if plan.env_file else None,
        "profile": plan.profile,
        "source_env": str(plan.source_env) if plan.source_env else None,
        "status": "planned",
    }


if __name__ == "__main__":
    raise SystemExit(main())
