"""The repository must be installable and locatable from a consuming project."""

from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

import codify_virtuoso
from codify_virtuoso import paths


ROOT = Path(__file__).parents[1]
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_distribution_metadata_declares_one_installable_package() -> None:
    project = PYPROJECT["project"]
    assert project["name"] == "codify-virtuoso"
    assert project["version"] == codify_virtuoso.__version__
    assert PYPROJECT["tool"]["setuptools"]["packages"]["find"]["where"] == ["src"]


def test_declared_python_floor_matches_the_source_it_must_parse() -> None:
    # terminal_labels.py uses a PEP 701 f-string, which 3.11 rejects.
    assert PYPROJECT["project"]["requires-python"] == ">=3.12"


def test_bridge_is_a_declared_dependency_rather_than_an_assumed_sibling() -> None:
    dependencies = PYPROJECT["project"]["dependencies"]
    assert any(item.startswith("virtuoso-bridge") for item in dependencies), dependencies


def test_repository_resolves_from_the_package_without_a_sibling_assumption() -> None:
    assert paths.repo_root() == ROOT
    assert paths.scripts_root() == ROOT / "scripts"
    assert paths.script("render/verify_schematic_netlist.py") == ROOT / "scripts/render/verify_schematic_netlist.py"


def test_explicit_root_environment_variable_overrides_the_checkout(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv(paths.ROOT_ENV, str(ROOT))
    assert paths.repo_root() == ROOT

    monkeypatch.setenv(paths.ROOT_ENV, str(tmp_path))
    with pytest.raises(FileNotFoundError):
        paths.repo_root()


def test_script_resolution_rejects_paths_outside_the_command_tree() -> None:
    with pytest.raises(ValueError):
        paths.script("../README.md")
    with pytest.raises(FileNotFoundError):
        paths.script("render/does_not_exist.py")
