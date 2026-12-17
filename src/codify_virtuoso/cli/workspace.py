"""codify workspace: create a workspace, and check that this machine and the workspace can run Codify."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from ..config import PdkFieldsBlank, load_workspace_identity
from ..operations import workspace as ops
from ..session import verify_bridge_connection
from ..workspace.environment import check_environment
from ..workspace.project import Workspace, WorkspaceNotFound


def register(groups, common: argparse.ArgumentParser) -> None:
    group = groups.add_parser("workspace", help="create a workspace; check it and its Bridge session", parents=[common])
    verbs = group.add_subparsers(dest="verb", required=True, metavar="VERB")

    init = verbs.add_parser("init", parents=[common],
                            help="write config/project.toml (PDK fields left blank) and create designs/")
    init.add_argument("root", nargs="?", type=Path, default=Path("."), help="workspace root (default: current directory)")
    init.add_argument("--library", required=True, help="the writable OA library name")
    init.add_argument("--profile", required=True, help="the Bridge profile for this library")
    init.add_argument("--oa-root", type=Path, required=True, help="absolute OA library directory (must exist)")
    init.add_argument("--run-root", type=Path, required=True, help="absolute root for runs (outside the repository)")
    init.add_argument("--raw-run-root", type=Path, help="absolute raw Spectre run root (default: <run root>/raw)")
    init.add_argument("--maestro-results-root", type=Path,
                      help="absolute root where Virtuoso writes Maestro histories (adds [maestro])")
    env = init.add_mutually_exclusive_group(required=True)
    env.add_argument("--bridge-env", type=Path, help="existing private Bridge env file to reference")
    env.add_argument("--bridge-env-source", type=Path, help="Bridge env to copy (mode 600) to private/bridge.env")
    init.add_argument("--plan", action="store_true", help="print the file that would be written; write nothing")
    init.set_defaults(handler=_init, needs_workspace=False)

    check = verbs.add_parser("check", parents=[common],
                             help="environment + config checks, then the Bridge probe (profile, CIW, live window)")
    check.add_argument("--offline", action="store_true", help="skip the Bridge probe")
    check.set_defaults(handler=_check, needs_workspace=False)

    dialogs = verbs.add_parser("dialogs", parents=[common],
                               help="read-only: is a dialog blocking Virtuoso? Names it; sends no SKILL, presses nothing")
    dialogs.add_argument("--profile", help="Bridge profile (default: the library's profile)")
    dialogs.set_defaults(handler=_dialogs, needs_workspace=False)


def _init(args: argparse.Namespace, _parser):
    kwargs = dict(library=args.library, profile=args.profile, oa_root=args.oa_root, run_root=args.run_root,
                  bridge_env=args.bridge_env, bridge_env_source=args.bridge_env_source,
                  raw_run_root=args.raw_run_root, maestro_results_root=args.maestro_results_root)
    if args.plan:
        return {"status": "planned", **ops.plan_init(args.root, **kwargs)}, 0
    return ops.init(args.root, **kwargs), 0


def _check(args: argparse.Namespace, _parser):
    """A new machine (no workspace): the machine only. Blank PDK fields: the machine and Bridge, and the list."""
    try:
        config_path = Workspace.locate(getattr(args, "workspace", None))
    except WorkspaceNotFound:
        if getattr(args, "workspace", None) is not None:
            raise
        report = check_environment(config_path=None)
        return {"status": report["status"], "checks": report["checks"], "workspace": None}, _code(report["status"])

    workspace = {"config": str(config_path), "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest()}
    try:
        ws = Workspace.at(config_path)
    except PdkFieldsBlank as blank:
        report = check_environment(config_path=None)
        result = {"status": "blocked", "checks": report["checks"], "workspace": workspace, "pdk_blank": blank.fields}
        if not args.offline:
            result["bridge"] = _probe_identity(config_path)
        return result, 1

    report = check_environment(config_path=ws.config_path)
    result: dict[str, object] = {"status": report["status"], "checks": report["checks"],
                                 "workspace": {"root": str(ws.root), **workspace}}
    if not args.offline and report["status"] == "ready":
        try:
            result["bridge"] = {"status": "ok", **ws.session().evidence}
        except Exception as error:
            result["bridge"] = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
            result["status"] = "blocked"
    return result, _code(result["status"])


def _dialogs(args: argparse.Namespace, _parser):
    """Inspect the CIW's X11 windows without sending SKILL, so it answers while the CIW is blocked."""
    import os
    from virtuoso_bridge import VirtuosoClient
    from virtuoso_bridge.env import load_vb_env, set_runtime_env_file
    from .. import dialogs

    identity = load_workspace_identity(Workspace.locate(getattr(args, "workspace", None)))
    profile = args.profile or identity.profile
    os.environ["VB_PROFILE"] = profile
    set_runtime_env_file(identity.env_file)
    load_vb_env()
    report = dialogs.inspect(VirtuosoClient.from_env(profile=profile))
    code = {"clear": 0, "blocked": 2}.get(report.get("status"), 1)
    return {"status": report.get("status"), "message": dialogs.describe(report), **report}, code


def _probe_identity(config_path: Path) -> dict[str, object]:
    """The Bridge probe from the workspace identity alone (works before the PDK fields are filled)."""
    try:
        identity = load_workspace_identity(config_path)
        session = verify_bridge_connection(env_file=identity.env_file, expected_profile=identity.profile,
                                           require_live_window=identity.require_live_window,
                                           probe_skill=identity.probe_skill,
                                           probe_expected_output=identity.probe_expected_output)
        return {"status": "ok", **session.evidence}
    except Exception as error:
        return {"status": "failed", "error": f"{type(error).__name__}: {error}"}


def _code(status: object) -> int:
    return 0 if status == "ready" else 1
