#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _absolute(value: object, label: str) -> Path:
    if not isinstance(value, str) or not value.startswith("/"):
        raise ValueError(f"{label} must be an absolute path")
    return Path(value)


def _inside(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


def _load_paths(
    policy: dict[str, Any],
) -> tuple[
    Path,
    list[Path],
    list[Path],
    dict[Path, Path],
    list[Path],
    list[Path],
]:
    cadence_root = _absolute(policy.get("cadence_root"), "cadence_root")

    home_values = policy.get("home_roots")
    if not isinstance(home_values, list) or not home_values:
        raise ValueError("home_roots must be a non-empty list")
    home_roots = [_absolute(value, "home root") for value in home_values]
    for home_root in home_roots:
        if _inside(home_root, cadence_root):
            raise ValueError("home root must remain outside cadence_root")

    contexts = policy.get("design_contexts")
    if not isinstance(contexts, list) or not contexts:
        raise ValueError("design_contexts must be a non-empty list")

    claimed_roots: list[Path] = []
    for index, context in enumerate(contexts):
        if not isinstance(context, dict):
            raise ValueError(f"design_contexts[{index}] must be a mapping")
        oa = _absolute(context.get("oa_library"), f"design_contexts[{index}].oa_library")
        runs = _absolute(context.get("runs_root"), f"design_contexts[{index}].runs_root")
        if oa == runs or oa.parent != runs.parent:
            raise ValueError("OA library and runs root must be distinct sibling roots")
        if not _inside(oa, cadence_root) or not _inside(runs, cadence_root):
            raise ValueError("OA library and runs root must remain under cadence_root")
        claimed_roots.extend((oa, runs))

    support_values = policy.get("cadence_support_files", [])
    if not isinstance(support_values, list):
        raise ValueError("cadence_support_files must be a list")
    support_files = [_absolute(value, "cadence support file") for value in support_values]
    for support in support_files:
        if not _inside(support, cadence_root):
            raise ValueError("cadence support file must remain under cadence_root")

    symlink_values = policy.get("cadence_support_symlinks", [])
    if not isinstance(symlink_values, list):
        raise ValueError("cadence_support_symlinks must be a list")
    support_symlinks: dict[Path, Path] = {}
    for index, item in enumerate(symlink_values):
        if not isinstance(item, dict):
            raise ValueError(f"cadence_support_symlinks[{index}] must be a mapping")
        link = _absolute(item.get("path"), f"cadence_support_symlinks[{index}].path")
        target = _absolute(
            item.get("target"), f"cadence_support_symlinks[{index}].target"
        )
        if not _inside(link, cadence_root):
            raise ValueError("Cadence support symlink must remain under cadence_root")
        support_symlinks[link] = target

    runtime_values = policy.get("cadence_runtime_roots", [])
    if not isinstance(runtime_values, list):
        raise ValueError("cadence_runtime_roots must be a list")
    runtime_roots = [_absolute(value, "Cadence runtime root") for value in runtime_values]
    for runtime_root in runtime_roots:
        if not _inside(runtime_root, cadence_root):
            raise ValueError("Cadence runtime root must remain under cadence_root")

    runtime_file_values = policy.get("cadence_runtime_files", [])
    if not isinstance(runtime_file_values, list):
        raise ValueError("cadence_runtime_files must be a list")
    runtime_files = [
        _absolute(value, "Cadence runtime file") for value in runtime_file_values
    ]
    for runtime_file in runtime_files:
        if not _inside(runtime_file, cadence_root):
            raise ValueError("Cadence runtime file must remain under cadence_root")

    opaque_roots = claimed_roots + runtime_roots
    for index, root in enumerate(opaque_roots):
        for other in opaque_roots[index + 1 :]:
            if _inside(root, other) or _inside(other, root):
                raise ValueError("declared design and runtime roots must not overlap")

    all_claims = opaque_roots + support_files + list(support_symlinks) + runtime_files
    if len(set(all_claims)) != len(all_claims):
        raise ValueError("declared Cadence paths must be unique")
    return (
        cadence_root,
        claimed_roots,
        support_files,
        support_symlinks,
        runtime_roots,
        runtime_files,
    )


def check_storage_layout(policy: dict[str, Any]) -> list[str]:
    (
        cadence_root,
        claimed_roots,
        support_files,
        support_symlinks,
        runtime_roots,
        runtime_files,
    ) = _load_paths(policy)
    issues: list[str] = []

    if not cadence_root.is_dir():
        return [f"cadence_root does not exist: {cadence_root}"]

    for root in claimed_roots:
        if not root.is_dir():
            issues.append(f"declared design root does not exist: {root}")
    for root in runtime_roots:
        if root.is_symlink() or not root.is_dir():
            issues.append(f"declared Cadence runtime root is not a directory: {root}")
    for runtime_file in runtime_files:
        if runtime_file.is_symlink() or not runtime_file.is_file():
            issues.append(
                f"declared Cadence runtime file is not a regular file: {runtime_file}"
            )
    for support in support_files:
        if support.is_symlink():
            issues.append(f"declare Cadence support symlink with its target: {support}")
        elif not support.is_file():
            issues.append(f"declared Cadence support file does not exist: {support}")
    for link, target in support_symlinks.items():
        if not link.is_symlink():
            issues.append(f"declared Cadence support symlink does not exist: {link}")
        elif link.resolve(strict=False) != target.resolve(strict=False):
            issues.append(
                f"Cadence support symlink target disagrees: {link} -> "
                f"{link.resolve(strict=False)} (expected {target.resolve(strict=False)})"
            )

    def scan(directory: Path) -> None:
        for entry in sorted(directory.iterdir(), key=lambda item: item.name):
            if entry in support_files or entry in support_symlinks or entry in runtime_files:
                continue
            if entry in claimed_roots:
                continue
            if entry in runtime_roots:
                continue
            if any(
                root.is_relative_to(entry)
                for root in claimed_roots
                + runtime_roots
                + support_files
                + list(support_symlinks)
                + runtime_files
            ):
                if entry.is_dir() and not entry.is_symlink():
                    scan(entry)
                else:
                    issues.append(f"design-container path is not a directory: {entry}")
                continue
            issues.append(f"unclaimed path under cadence_root: {entry}")

    scan(cadence_root)
    return sorted(set(issues))


def load_policy(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("storage policy must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that a Cadence root contains only declared Cadence paths."
    )
    parser.add_argument("policy", type=Path, help="JSON storage policy")
    args = parser.parse_args(argv)

    try:
        issues = check_storage_layout(load_policy(args.policy))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))

    if issues:
        for issue in issues:
            print(issue)
        return 1
    print("OK: Cadence storage contains only declared Cadence paths.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
