"""Run hash-bound Maestro exports as independent standalone Spectre jobs."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
from threading import Lock
from typing import Any, Callable

from ..config import ProjectConfig
from .maestro_common import maestro_view_exists
from .maestro_multi_analysis import (
    export_readback_test_netlist,
    selected_readback_export_test,
    validate_readback_export_contract,
)
from .maestro_readback import (
    assert_setup_matches_readback,
    build_readback_manifest,
    export_contract_from_readback,
    read_saved_maestro_setup,
)


KIND = "standalone_spectre_campaign_v1"
COORDINATE_KIND = "spectre_coordinate_set_v1"
DEFAULT_WORKERS = 4
DEFAULT_BATCH_SIZE = 16
DEFAULT_TIMEOUT_S = 900
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ASSIGNMENT = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)=([^\s\\]+)")
_TOKEN = re.compile(r"[^\s\\]+")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("JSON root must be an object: {}".format(path))
    return value


def _require_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("{} must contain only letters, digits, '.', '_' or '-'".format(field))
    return value


def validate_campaign(manifest: dict[str, Any], config: ProjectConfig) -> dict[str, Any]:
    """Validate the runner-only contract without opening a Bridge session."""
    if manifest.get("kind") != KIND or manifest.get("schema_version") != "0.1":
        raise ValueError("unsupported standalone Spectre campaign manifest")
    maestro = manifest.get("maestro")
    if not isinstance(maestro, dict) or set(maestro) != {"library", "cell", "view"}:
        raise ValueError("manifest requires exactly maestro library, cell, and view")
    if maestro["library"] != config.library.name:
        raise ValueError("manifest Maestro identity does not match the configured library")
    _require_identifier(maestro["view"], "maestro.view")
    _require_identifier(maestro["cell"], "maestro.cell")
    if "saved_readback" in manifest:
        raise ValueError("manifest must not pin saved_readback; the runner snapshots the named current Maestro view")
    tests = manifest.get("tests")
    if not isinstance(tests, list) or not tests:
        raise ValueError("manifest requires one or more named tests")
    names: set[str] = set()
    for test in tests:
        if not isinstance(test, dict) or set(test) != {"name", "required_raw_files"}:
            raise ValueError("each test requires exactly name and required_raw_files")
        name = _require_identifier(test["name"], "test.name")
        if name in names:
            raise ValueError("test names must be unique")
        names.add(name)
        files = test["required_raw_files"]
        if not isinstance(files, list) or not files or not all(
            isinstance(item, str) and item and not Path(item).is_absolute() and ".." not in Path(item).parts
            for item in files
        ):
            raise ValueError("test required_raw_files must be nonempty relative paths")
    locations = manifest.get("run_locations")
    if not isinstance(locations, dict) or set(locations) != {"raw_root"}:
        raise ValueError("manifest requires run_locations.raw_root")
    if Path(locations["raw_root"]).resolve() != config.raw_run_root.resolve():
        raise ValueError("manifest raw_root must equal the configured raw_run_root")
    scheduler = manifest.get("scheduler", {})
    if not isinstance(scheduler, dict) or set(scheduler) - {"workers_W", "batch_size_per_worker_B"}:
        raise ValueError("scheduler supports only workers_W and batch_size_per_worker_B")
    workers = scheduler.get("workers_W", DEFAULT_WORKERS)
    batch_size = scheduler.get("batch_size_per_worker_B", DEFAULT_BATCH_SIZE)
    if not isinstance(workers, int) or not isinstance(batch_size, int) or workers < 1 or batch_size < 1:
        raise ValueError("scheduler workers_W and batch_size_per_worker_B must be positive integers")
    runtime = manifest.get("runtime", {})
    if not isinstance(runtime, dict) or set(runtime) - {"use_ade_context"}:
        raise ValueError("runtime supports only use_ade_context")
    use_ade_context = runtime.get("use_ade_context", False)
    if not isinstance(use_ade_context, bool):
        raise ValueError("runtime.use_ade_context must be boolean")
    return {"maestro": maestro, "tests": tests,
            "workers_W": workers, "batch_size_per_worker_B": batch_size, "use_ade_context": use_ade_context}


def validate_coordinates(coordinates: dict[str, Any]) -> list[dict[str, Any]]:
    if coordinates.get("kind") != COORDINATE_KIND or coordinates.get("schema_version") != "0.1":
        raise ValueError("unsupported Spectre coordinate manifest")
    rows = coordinates.get("coordinates")
    if not isinstance(rows, list) or not rows:
        raise ValueError("coordinate manifest requires a nonempty coordinates list")
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"coordinate_id", "overrides"}:
            raise ValueError("each coordinate requires exactly coordinate_id and overrides")
        coordinate_id = _require_identifier(row["coordinate_id"], "coordinate_id")
        if coordinate_id in seen:
            raise ValueError("coordinate_id values must be unique")
        seen.add(coordinate_id)
        overrides = row["overrides"]
        if not isinstance(overrides, dict):
            raise ValueError("coordinate overrides must be an object")
        for name in overrides:
            _require_identifier(name, "coordinate override")
        if not all(isinstance(value, str) and _TOKEN.fullmatch(value) for value in overrides.values()):
            raise ValueError("coordinate override values must be compact Spectre tokens")
        normalized.append({"coordinate_id": coordinate_id, "overrides": dict(overrides)})
    return normalized


def validate_derived_overrides(value: dict[str, Any]) -> dict[str, dict[str, str]]:
    if value.get("kind") != "spectre_derived_overrides_v1" or value.get("schema_version") != "0.1":
        raise ValueError("unsupported derived override manifest")
    rows = value.get("derived_overrides")
    if not isinstance(rows, dict):
        raise ValueError("derived override manifest requires derived_overrides")
    normalized: dict[str, dict[str, str]] = {}
    for coordinate_id, overrides in rows.items():
        _require_identifier(coordinate_id, "derived coordinate_id")
        if not isinstance(overrides, dict) or not overrides:
            raise ValueError("derived overrides must be nonempty objects")
        for name, token in overrides.items():
            _require_identifier(name, "derived override")
            if not isinstance(token, str) or not _TOKEN.fullmatch(token):
                raise ValueError("derived override values must be compact Spectre tokens")
        normalized[coordinate_id] = dict(overrides)
    return normalized


def schedule_waves(coordinates: list[dict[str, Any]], workers: int, batch_size: int) -> list[list[list[dict[str, Any]]]]:
    """Partition ordered coordinates into deterministic W queues of at most B items."""
    waves: list[list[list[dict[str, Any]]]] = []
    capacity = workers * batch_size
    for start in range(0, len(coordinates), capacity):
        queues = [[] for _ in range(workers)]
        for index, coordinate in enumerate(coordinates[start:start + capacity]):
            queues[index % workers].append(coordinate)
        waves.append([queue for queue in queues if queue])
    return waves


def _parameter_span(text: str) -> tuple[int, int]:
    match = re.search(r"(?m)^parameters\b", text)
    if match is None:
        raise ValueError("source deck has no top-level parameters statement")
    start, end = match.start(), match.end()
    while True:
        newline = text.find("\n", end)
        if newline < 0:
            return start, len(text)
        end = newline + 1
        if not text[start:end].rstrip().endswith("\\"):
            return start, end


def render_deck(source: Path, overrides: dict[str, str]) -> str:
    """Replace declared coordinate values only in the exported parameter statement."""
    text = source.read_text(encoding="utf-8")
    start, end = _parameter_span(text)
    statement = text[start:end]
    counts = {name: 0 for name in overrides}
    for match in _ASSIGNMENT.finditer(statement):
        if match.group(1) in counts:
            counts[match.group(1)] += 1
    if any(count != 1 for count in counts.values()):
        raise ValueError("source deck controlled assignments are not unique: {}".format(counts))
    rendered = _ASSIGNMENT.sub(
        lambda match: "{}={}".format(match.group(1), overrides[match.group(1)])
        if match.group(1) in overrides else match.group(0), statement,
    )
    return text[:start] + rendered + text[end:]


def parametric_sweep_from_test(test: dict[str, Any]) -> dict[str, Any] | None:
    """Recover the one saved Maestro list sweep represented in the readback."""
    variables = test.get("variables")
    if not isinstance(variables, dict):
        raise ValueError("saved test variables must be an object")
    candidates = []
    for name, value in variables.items():
        if isinstance(value, str) and "," in value:
            values = value.split(",")
            if len(values) < 2 or not all(_TOKEN.fullmatch(item) for item in values):
                raise ValueError("saved parametric sweep values must be compact Spectre tokens")
            candidates.append({"variable": name, "values": values})
    if len(candidates) > 1:
        raise ValueError("saved test has more than one comma-delimited parametric sweep")
    return candidates[0] if candidates else None


def _wrap_analysis_sweep(text: str, sweep: dict[str, Any]) -> str:
    """Render a saved list sweep around exactly one exported Spectre analysis."""
    variable, values = sweep["variable"], sweep["values"]
    pattern = re.compile(r"(?m)^(?P<analysis>\s*(?P<name>\S+)\s+(?:dc|ac|sp|hb|tran)\b[^\n]*(?:\n\+[^\n]*)*)")
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise ValueError("exported deck must contain exactly one analysis for a saved parametric sweep")
    match = matches[0]
    wrapper = "sweep{} sweep param={} values=[{}] {{\n{}\n}}".format(
        match.group("name"), variable, " ".join(values), match.group("analysis")
    )
    return text[:match.start()] + wrapper + text[match.end():]


def _spectre_complete(log: str, returncode: int | None, timed_out: bool, raw: Path, required: list[str]) -> tuple[str, int | None]:
    match = re.search(r"spectre completes with (\d+) errors", log.lower())
    errors = int(match.group(1)) if match else None
    complete = not timed_out and returncode == 0 and errors == 0 and all((raw / name).is_file() for name in required)
    return ("completed" if complete else "simulation_failed", errors)


def _decoded(stream: object) -> str:
    """Return captured output as text whether the caller handed back str or bytes."""
    if stream is None:
        return ""
    if isinstance(stream, bytes):
        return stream.decode("utf-8", errors="replace")
    return str(stream)


def execute_spectre_deck(*, deck: Path, target: Path, required_raw_files: list[str], cshrc: Path, pdk_runtime_csh: Path,
                         model_root: Path, beol_stack: str, use_ade_context: bool = False,
                         timeout_s: int = DEFAULT_TIMEOUT_S) -> dict[str, Any]:
    """Execute one already-rendered deck in place and retain its logs and raw PSF below `target`.

    The deck's own directory is the Spectre working directory; `target/logs` and `target/raw/psf` are created here.
    Shared by the coordinate campaign and the deck-experiment runner so both invoke Spectre identically.
    """
    logs, raw = target / "logs", target / "raw" / "psf"
    logs.mkdir(parents=True)
    raw.parent.mkdir(parents=True)
    command = ["spectre", deck.name, "+escchars"]
    ahdl_simdb: Path | None = None
    if use_ade_context:
        # Preserve the Maestro runtime contract without sharing its mutable cache.
        ahdl_simdb = target / "ahdl" / "input.ahdlSimDB"
        ahdl_simdb.parent.mkdir()
        command.extend(["-env", "ade", "-ahdllibdir", str(ahdl_simdb)])
    command.extend(["+log", str(logs / "spectre.out"), "-format", "psfascii", "-raw", str(raw)])
    shell = "source {}; source {}; exec {}".format(
        shlex.quote(str(cshrc)), shlex.quote(str(pdk_runtime_csh)), shlex.join(command)
    )
    started = time.monotonic()
    try:
        # Keep terminal process-group signals from reaching concurrent Spectre jobs.
        completed = subprocess.run(["csh", "-fc", shell], cwd=deck.parent, text=True, capture_output=True,
                                   timeout=timeout_s, start_new_session=True)
        returncode, timed_out = completed.returncode, False
        stdout, stderr = completed.stdout or "", completed.stderr or ""
    except subprocess.TimeoutExpired as error:
        returncode, timed_out = None, True
        # TimeoutExpired carries raw bytes even under text=True, so decode before
        # writing. Letting them through raised TypeError inside the timeout
        # handler and failed the whole campaign instead of this one coordinate.
        stdout, stderr = _decoded(error.stdout), _decoded(error.stderr)
    (logs / "stdout.txt").write_text(stdout, encoding="utf-8")
    (logs / "stderr.txt").write_text(stderr, encoding="utf-8")
    log_path = logs / "spectre.out"
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    status, errors = _spectre_complete(log, returncode, timed_out, raw, required_raw_files)
    return {"status": status, "rendered_deck": str(deck), "rendered_deck_sha256": sha256(deck),
            "command": command, "returncode": returncode, "timed_out": timed_out, "spectre_errors": errors,
            "wall_time_s": time.monotonic() - started, "raw_psf": str(raw), "required_raw_files": required_raw_files,
            "runtime": {"use_ade_context": use_ade_context, "ahdl_simdb": str(ahdl_simdb) if ahdl_simdb else None,
                        "pdk_runtime_csh": str(pdk_runtime_csh), "pdk_runtime_csh_sha256": sha256(pdk_runtime_csh),
                        "model_root": str(model_root), "beol_stack": beol_stack},
            "logs": {"spectre": str(log_path), "stdout": str(logs / "stdout.txt"), "stderr": str(logs / "stderr.txt")}}


def run_coordinate_test(*, source_deck: Path, target: Path, overrides: dict[str, str], required_raw_files: list[str],
                        cshrc: Path, pdk_runtime_csh: Path, model_root: Path, beol_stack: str, use_ade_context: bool = False,
                        timeout_s: int = DEFAULT_TIMEOUT_S, parametric_sweep: dict[str, Any] | None = None) -> dict[str, Any]:
    """Copy, render, execute, and retain one coordinate/test raw result."""
    netlist = target / "netlist"
    shutil.copytree(source_deck.parent, netlist)
    deck = netlist / source_deck.name
    rendered = render_deck(source_deck, overrides)
    if parametric_sweep is not None:
        rendered = _wrap_analysis_sweep(rendered, parametric_sweep)
    deck.write_text(rendered, encoding="utf-8")
    executed = execute_spectre_deck(deck=deck, target=target, required_raw_files=required_raw_files, cshrc=cshrc,
                                    pdk_runtime_csh=pdk_runtime_csh, model_root=model_root, beol_stack=beol_stack,
                                    use_ade_context=use_ade_context, timeout_s=timeout_s)
    return {"status": executed["status"], "source_deck": str(source_deck), "source_deck_sha256": sha256(source_deck),
            **{key: value for key, value in executed.items() if key != "status"}, "parametric_sweep": parametric_sweep}


def export_campaign_source_decks(*, config: ProjectConfig, campaign_path: Path, target: Path) -> dict[str, Any]:
    """Freeze one current saved-Maestro setup and export its named source decks."""
    campaign = load_json(campaign_path)
    contract = validate_campaign(campaign, config)
    if target.exists():
        raise FileExistsError("refusing to overwrite pinned source-deck evidence: {}".format(target))
    target.mkdir(parents=True)
    shutil.copy2(campaign_path, target / "campaign.json")
    record: dict[str, Any] = {
        "kind": "standalone_spectre_pinned_source_decks_v1",
        "status": "running",
        "campaign": str(campaign_path),
        "campaign_sha256": sha256(campaign_path),
        "maestro": contract["maestro"],
        "tests": [item["name"] for item in contract["tests"]],
        "started_at_utc": utc_now(),
    }
    write_json(target / "manifest.json", record)
    try:
        from ..session import connect_verified

        session = connect_verified(config, library_name=contract["maestro"]["library"])
        record["bridge"] = session.evidence
        maestro = contract["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
            raise FileNotFoundError("saved Maestro view does not exist")
        maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=maestro.get("view", "maestro"))
        try:
            current_setup = read_saved_maestro_setup(session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro"))
        finally:
            session.client.maestro.close_session(maestro_session)
        readback = build_readback_manifest(current_setup, bridge=session.evidence)
        frozen_readback = target / "saved-maestro-readback.json"
        write_json(frozen_readback, readback)
        record["saved_maestro_snapshot"] = {
            "path": str(frozen_readback),
            "sha256": sha256(frozen_readback),
            "setup_sha256": readback["setup_sha256"],
        }
        saved_contract = export_contract_from_readback(readback, {item["name"] for item in contract["tests"]})
        validate_readback_export_contract(saved_contract)
        if {key: saved_contract["maestro"][key] for key in ("library", "cell", "view")} != maestro:
            raise ValueError("saved readback Maestro identity does not match the campaign manifest")
        source_decks: dict[str, Any] = {}
        for test in contract["tests"]:
            exported = export_readback_test_netlist(session.client, saved_contract, test["name"], target / "source-decks" / test["name"])
            deck = Path(exported["deck"])
            saved_test = selected_readback_export_test(saved_contract, test["name"])
            source_decks[test["name"]] = {
                **exported,
                "sha256": sha256(deck),
                "parametric_sweep": parametric_sweep_from_test(saved_test),
                "required_raw_files": test["required_raw_files"],
            }
        maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=maestro.get("view", "maestro"))
        try:
            assert_setup_matches_readback(readback, read_saved_maestro_setup(session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro")))
        finally:
            session.client.maestro.close_session(maestro_session)
        record["source_decks"] = source_decks
        record["status"] = "completed"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error)}
    record["finished_at_utc"] = utc_now()
    write_json(target / "manifest.json", record)
    return record


def verify_pinned_source_decks(*, config: ProjectConfig, target: Path) -> dict[str, Any]:
    """Reread the named Maestro setup before reusing an existing deck set."""
    record = load_json(target / "manifest.json")
    if record.get("kind") != "standalone_spectre_pinned_source_decks_v1" or record.get("status") != "completed":
        raise ValueError("pinned source-deck evidence is not a completed export: {}".format(target))
    maestro = record.get("maestro")
    snapshot = record.get("saved_maestro_snapshot")
    if not isinstance(maestro, dict) or not isinstance(snapshot, dict):
        raise ValueError("pinned source-deck evidence lacks Maestro provenance")
    from ..session import connect_verified

    session = connect_verified(config, library_name=maestro["library"])
    maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=maestro.get("view", "maestro"))
    try:
        current = build_readback_manifest(read_saved_maestro_setup(session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro")), bridge=session.evidence)
    finally:
        session.client.maestro.close_session(maestro_session)
    if current["setup_sha256"] != snapshot.get("setup_sha256"):
        raise RuntimeError("current saved Maestro setup differs from pinned source-deck export: {}".format(target))
    for item in record.get("source_decks", {}).values():
        deck = Path(item["deck"])
        if not deck.is_file() or sha256(deck) != item.get("sha256"):
            raise RuntimeError("pinned source deck is absent or hash-mismatched: {}".format(deck))
    return record


def run_pinned_campaign(
    *,
    config: ProjectConfig,
    campaign_path: Path,
    coordinates_path: Path,
    run_id: str,
    pinned_source_decks: dict[str, Any],
    apply: bool,
    coordinate_completed: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Run coordinates from one previously hash-verified saved-Maestro deck set."""
    _require_identifier(run_id, "run_id")
    campaign = load_json(campaign_path)
    contract = validate_campaign(campaign, config)
    coordinates = validate_coordinates(load_json(coordinates_path))
    if set(pinned_source_decks) != {item["name"] for item in contract["tests"]}:
        raise ValueError("pinned source decks must match the declared campaign tests")
    pdk_runtime_csh = config.spectre.pdk_runtime_csh
    if not pdk_runtime_csh.is_file() or not os.access(pdk_runtime_csh, os.R_OK):
        raise FileNotFoundError("configured PDK runtime C-shell fragment is missing or unreadable: {}".format(pdk_runtime_csh))
    run_root = config.raw_run_root / run_id
    if run_root.exists():
        raise FileExistsError("refusing to overwrite raw run: {}".format(run_root))
    preview = {"status": "validated_dry_run", "run_root": str(run_root), "coordinates": len(coordinates),
               "tests": [item["name"] for item in contract["tests"]], "workers_W": contract["workers_W"],
               "batch_size_per_worker_B": contract["batch_size_per_worker_B"],
               "wave_capacity": contract["workers_W"] * contract["batch_size_per_worker_B"]}
    if not apply:
        return preview
    run_root.mkdir(parents=True)
    (run_root / "inputs").mkdir()
    shutil.copy2(campaign_path, run_root / "inputs" / "campaign.json")
    shutil.copy2(coordinates_path, run_root / "inputs" / "coordinates.json")
    write_json(run_root / "inputs" / "pinned-source-decks.json", pinned_source_decks)
    record: dict[str, Any] = {**preview, "kind": "standalone_spectre_pinned_campaign_v1", "status": "running", "run_id": run_id,
        "started_at_utc": utc_now(), "campaign_sha256": sha256(campaign_path), "coordinates_sha256": sha256(coordinates_path),
        "scheduler": {"workers_W": contract["workers_W"], "batch_size_per_worker_B": contract["batch_size_per_worker_B"],
                      "wave_capacity": contract["workers_W"] * contract["batch_size_per_worker_B"], "policy": "round_robin_worker_queues"},
        "runtime": {"use_ade_context": contract["use_ade_context"], "pdk_runtime_csh": str(pdk_runtime_csh),
                    "pdk_runtime_csh_sha256": sha256(pdk_runtime_csh), "model_root": str(config.spectre.model_root), "beol_stack": config.spectre.beol_stack},
        "pinned_source_decks": pinned_source_decks, "coordinates": {}}
    write_json(run_root / "manifest.json", record)
    try:
        cshrc_value = os.environ.get(config.spectre.cadence_cshrc_env)
        if not cshrc_value:
            raise RuntimeError("required Cadence shell environment variable is unset: {}".format(config.spectre.cadence_cshrc_env))
        cshrc = Path(cshrc_value)
        source_decks: dict[str, Path] = {}
        for name, item in pinned_source_decks.items():
            deck = Path(item["deck"])
            if not deck.is_file() or sha256(deck) != item.get("sha256"):
                raise ValueError("pinned source deck is absent or hash-mismatched: {}".format(deck))
            source_decks[name] = deck

        def run_one(coordinate: dict[str, Any]) -> dict[str, Any]:
            root = run_root / coordinate["coordinate_id"]
            root.mkdir()
            child: dict[str, Any] = {"coordinate_id": coordinate["coordinate_id"], "overrides": coordinate["overrides"], "status": "running", "tests": {}}
            write_json(root / "manifest.json", child)
            for test in contract["tests"]:
                source = pinned_source_decks[test["name"]]
                result = run_coordinate_test(source_deck=source_decks[test["name"]], target=root / test["name"], overrides=coordinate["overrides"], required_raw_files=test["required_raw_files"], cshrc=cshrc, pdk_runtime_csh=pdk_runtime_csh, model_root=config.spectre.model_root, beol_stack=config.spectre.beol_stack, use_ade_context=contract["use_ade_context"], parametric_sweep=source.get("parametric_sweep"))
                child["tests"][test["name"]] = result
                if result["status"] != "completed":
                    child["status"] = "simulation_failed"
                    break
            else:
                child["status"] = "completed"
            child["finished_at_utc"] = utc_now()
            write_json(root / "manifest.json", child)
            return child

        record_lock = Lock()

        def record_coordinate(child: dict[str, Any], wave_index: int) -> None:
            event = {"coordinate_id": child["coordinate_id"], "status": child["status"], "manifest": str(run_root / child["coordinate_id"] / "manifest.json"), "wave_index": wave_index}
            with record_lock:
                record["coordinates"][child["coordinate_id"]] = {"status": event["status"], "manifest": event["manifest"], "wave_index": wave_index}
                write_json(run_root / "manifest.json", record)
            if coordinate_completed is not None:
                coordinate_completed(event)

        def run_queue(queue: list[dict[str, Any]], wave_index: int) -> None:
            for coordinate in queue:
                record_coordinate(run_one(coordinate), wave_index)

        for wave_index, queues in enumerate(schedule_waves(coordinates, contract["workers_W"], contract["batch_size_per_worker_B"])):
            with ThreadPoolExecutor(max_workers=len(queues)) as pool:
                futures = [pool.submit(run_queue, queue, wave_index) for queue in queues]
                for future in as_completed(futures):
                    future.result()
        record["status"] = "completed" if all(item["status"] == "completed" for item in record["coordinates"].values()) else "completed_with_failures"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error)}
    record["finished_at_utc"] = utc_now()
    write_json(run_root / "manifest.json", record)
    return record


def run_campaign(
    *,
    config: ProjectConfig,
    campaign_path: Path,
    coordinates_path: Path,
    run_id: str,
    apply: bool,
    derived_overrides_path: Path | None = None,
    coordinate_completed: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Execute a saved-Maestro-derived standalone Spectre coordinate campaign."""
    _require_identifier(run_id, "run_id")
    campaign = load_json(campaign_path)
    contract = validate_campaign(campaign, config)
    coordinates = validate_coordinates(load_json(coordinates_path))
    derived_overrides = (
        validate_derived_overrides(load_json(derived_overrides_path))
        if derived_overrides_path is not None
        else {}
    )
    if derived_overrides_path is not None:
        coordinate_ids = {item["coordinate_id"] for item in coordinates}
        if set(derived_overrides) != coordinate_ids:
            raise ValueError("derived overrides must cover exactly the coordinate manifest")
    pdk_runtime_csh = config.spectre.pdk_runtime_csh
    if not pdk_runtime_csh.is_file() or not os.access(pdk_runtime_csh, os.R_OK):
        raise FileNotFoundError("configured PDK runtime C-shell fragment is missing or unreadable: {}".format(pdk_runtime_csh))
    pdk_runtime_csh_hash = sha256(pdk_runtime_csh)
    run_root = config.raw_run_root / run_id
    if run_root.exists():
        raise FileExistsError("refusing to overwrite raw run: {}".format(run_root))
    preview = {"status": "validated_dry_run", "run_root": str(run_root), "coordinates": len(coordinates),
               "tests": [item["name"] for item in contract["tests"]], "workers_W": contract["workers_W"],
               "batch_size_per_worker_B": contract["batch_size_per_worker_B"],
               "wave_capacity": contract["workers_W"] * contract["batch_size_per_worker_B"],
               "pdk_runtime_csh": str(pdk_runtime_csh), "pdk_runtime_csh_sha256": pdk_runtime_csh_hash}
    if not apply:
        return preview
    run_root.mkdir(parents=True)
    (run_root / "inputs").mkdir()
    shutil.copy2(campaign_path, run_root / "inputs" / "campaign.json")
    shutil.copy2(coordinates_path, run_root / "inputs" / "coordinates.json")
    if derived_overrides_path is not None:
        shutil.copy2(derived_overrides_path, run_root / "inputs" / "derived-overrides.json")
    record: dict[str, Any] = {**preview, "status": "running", "run_id": run_id, "started_at_utc": utc_now(),
        "campaign_sha256": sha256(campaign_path), "coordinates_sha256": sha256(coordinates_path),
        "scheduler": {"workers_W": contract["workers_W"], "batch_size_per_worker_B": contract["batch_size_per_worker_B"],
                      "wave_capacity": contract["workers_W"] * contract["batch_size_per_worker_B"], "policy": "round_robin_worker_queues"},
        "runtime": {"pdk_runtime_csh": str(pdk_runtime_csh), "pdk_runtime_csh_sha256": pdk_runtime_csh_hash,
                    "model_root": str(config.spectre.model_root), "beol_stack": config.spectre.beol_stack},
        "coordinates": {}}
    write_json(run_root / "manifest.json", record)
    try:
        from ..session import connect_verified

        session = connect_verified(config, library_name=contract["maestro"]["library"])
        record["bridge"] = session.evidence
        cshrc_value = os.environ.get(config.spectre.cadence_cshrc_env)
        if not cshrc_value:
            raise RuntimeError("required Cadence shell environment variable is unset: {}".format(config.spectre.cadence_cshrc_env))
        maestro = contract["maestro"]
        if not maestro_view_exists(session.client, maestro["library"], maestro["cell"], view=maestro.get("view", "maestro")):
            raise FileNotFoundError("saved Maestro view does not exist")
        maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=maestro.get("view", "maestro"))
        try:
            current_setup = read_saved_maestro_setup(session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro"))
        finally:
            session.client.maestro.close_session(maestro_session)
        readback = build_readback_manifest(current_setup, bridge=session.evidence)
        frozen_readback = run_root / "inputs" / "saved-maestro-readback.json"
        write_json(frozen_readback, readback)
        record["saved_maestro_snapshot"] = {
            "path": str(frozen_readback),
            "sha256": sha256(frozen_readback),
            "setup_sha256": readback["setup_sha256"],
        }
        saved_contract = export_contract_from_readback(readback, {item["name"] for item in contract["tests"]})
        validate_readback_export_contract(saved_contract)
        if {key: saved_contract["maestro"][key] for key in ("library", "cell", "view")} != maestro:
            raise ValueError("saved readback Maestro identity does not match the campaign manifest")
        source_decks: dict[str, Path] = {}
        for test in contract["tests"]:
            exported = export_readback_test_netlist(session.client, saved_contract, test["name"], run_root / "source-decks" / test["name"])
            source_decks[test["name"]] = Path(exported["deck"])
            saved_test = selected_readback_export_test(saved_contract, test["name"])
            parametric_sweep = parametric_sweep_from_test(saved_test)
            record.setdefault("source_decks", {})[test["name"]] = {**exported, "sha256": sha256(source_decks[test["name"]]), "parametric_sweep": parametric_sweep}
        maestro_session = session.client.maestro.open_session(maestro["library"], maestro["cell"], "r", view=maestro.get("view", "maestro"))
        try:
            assert_setup_matches_readback(readback, read_saved_maestro_setup(session.client, maestro["library"], maestro["cell"], session=maestro_session, view=maestro.get("view", "maestro")))
        finally:
            session.client.maestro.close_session(maestro_session)
        write_json(run_root / "manifest.json", record)
        cshrc = Path(cshrc_value)

        def run_one(coordinate: dict[str, Any]) -> dict[str, Any]:
            root = run_root / coordinate["coordinate_id"]
            root.mkdir()
            effective_overrides = {
                **coordinate["overrides"],
                **derived_overrides.get(coordinate["coordinate_id"], {}),
            }
            child: dict[str, Any] = {
                "coordinate_id": coordinate["coordinate_id"],
                "overrides": coordinate["overrides"],
                "derived_overrides": derived_overrides.get(coordinate["coordinate_id"], {}),
                "effective_overrides": effective_overrides,
                "status": "running",
                "tests": {},
            }
            write_json(root / "manifest.json", child)
            for test in contract["tests"]:
                result = run_coordinate_test(source_deck=source_decks[test["name"]], target=root / test["name"], overrides=effective_overrides, required_raw_files=test["required_raw_files"], cshrc=cshrc, pdk_runtime_csh=pdk_runtime_csh, model_root=config.spectre.model_root, beol_stack=config.spectre.beol_stack, use_ade_context=contract["use_ade_context"], parametric_sweep=record["source_decks"][test["name"]]["parametric_sweep"])
                child["tests"][test["name"]] = result
                if result["status"] != "completed":
                    child["status"] = "simulation_failed"
                    break
            else:
                child["status"] = "completed"
            child["finished_at_utc"] = utc_now()
            write_json(root / "manifest.json", child)
            return child

        record_lock = Lock()

        def record_coordinate(child: dict[str, Any], wave_index: int) -> None:
            event = {
                "coordinate_id": child["coordinate_id"],
                "status": child["status"],
                "manifest": str(run_root / child["coordinate_id"] / "manifest.json"),
                "wave_index": wave_index,
            }

            # A progress event is emitted only after both retained manifests agree.
            with record_lock:
                record["coordinates"][child["coordinate_id"]] = {
                    "status": event["status"],
                    "manifest": event["manifest"],
                    "wave_index": event["wave_index"],
                }
                write_json(run_root / "manifest.json", record)

            if coordinate_completed is not None:
                coordinate_completed(event)

        def run_queue(queue: list[dict[str, Any]], wave_index: int) -> list[dict[str, Any]]:
            children = []

            for coordinate in queue:
                child = run_one(coordinate)
                record_coordinate(child, wave_index)
                children.append(child)

            return children

        for wave_index, queues in enumerate(schedule_waves(coordinates, contract["workers_W"], contract["batch_size_per_worker_B"])):
            with ThreadPoolExecutor(max_workers=len(queues)) as pool:
                futures = [pool.submit(run_queue, queue, wave_index) for queue in queues]
                for future in as_completed(futures):
                    future.result()
        record["status"] = "completed" if all(item["status"] == "completed" for item in record["coordinates"].values()) else "completed_with_failures"
    except Exception as error:
        record["status"] = "failed"
        record["error"] = {"type": type(error).__name__, "message": str(error)}
    record["finished_at_utc"] = utc_now()
    write_json(run_root / "manifest.json", record)
    return record
