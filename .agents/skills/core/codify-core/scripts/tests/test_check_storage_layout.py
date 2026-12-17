from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest


MODULE_PATH = Path(__file__).parents[1] / "check_storage_layout.py"
SPEC = importlib.util.spec_from_file_location("check_storage_layout", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class StorageLayoutTest(unittest.TestCase):
    def make_policy(self, root: Path) -> dict:
        cadence = root / "cadence-context"
        technology = cadence / "TECH"
        return {
            "home_roots": [str(root / "project-root")],
            "cadence_root": str(cadence),
            "design_contexts": [
                {
                    "oa_library": str(technology / "example"),
                    "runs_root": str(technology / "example_runs"),
                }
            ],
            "cadence_support_files": [str(technology / "cds.lib")],
        }

    def populate_allowed_layout(self, policy: dict) -> None:
        for context in policy["design_contexts"]:
            Path(context["oa_library"]).mkdir(parents=True)
            Path(context["runs_root"]).mkdir(parents=True)
        support = Path(policy["cadence_support_files"][0])
        support.parent.mkdir(parents=True, exist_ok=True)
        support.write_text("DEFINE example ./example\n", encoding="utf-8")

    def test_accepts_only_claimed_design_contexts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            policy = self.make_policy(Path(directory))
            self.populate_allowed_layout(policy)
            self.assertEqual(MODULE.check_storage_layout(policy), [])

    def test_reports_an_unclaimed_file_under_cadence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            policy = self.make_policy(Path(directory))
            self.populate_allowed_layout(policy)
            cadence = Path(policy["cadence_root"])
            (cadence / "notes.txt").write_text("not design data\n", encoding="utf-8")
            issues = MODULE.check_storage_layout(policy)
            self.assertTrue(any("notes.txt" in issue for issue in issues))

    def test_requires_oa_and_runs_to_be_distinct_siblings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            policy = self.make_policy(Path(directory))
            context = policy["design_contexts"][0]
            context["runs_root"] = str(Path(context["oa_library"]) / "runs")
            with self.assertRaisesRegex(ValueError, "sibling"):
                MODULE.check_storage_layout(policy)

    def test_rejects_home_roots_inside_cadence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            policy = self.make_policy(Path(directory))
            policy["home_roots"] = [str(Path(policy["cadence_root"]) / "source")]
            with self.assertRaisesRegex(ValueError, "home root"):
                MODULE.check_storage_layout(policy)

    def test_accepts_a_support_symlink_only_at_its_declared_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            policy = self.make_policy(root)
            self.populate_allowed_layout(policy)
            target = root / "designkits" / "setup" / "pdk.cdsinit"
            target.parent.mkdir(parents=True)
            target.write_text("; PDK setup\n", encoding="utf-8")
            link = Path(policy["cadence_root"]) / ".cdsinit"
            link.symlink_to(target)
            policy["cadence_support_symlinks"] = [
                {"path": str(link), "target": str(target)}
            ]
            self.assertEqual(MODULE.check_storage_layout(policy), [])

            other = root / "project-root" / ".cdsinit"
            other.parent.mkdir(parents=True, exist_ok=True)
            other.write_text("; unrelated setup\n", encoding="utf-8")
            link.unlink()
            link.symlink_to(other)
            issues = MODULE.check_storage_layout(policy)
            self.assertTrue(any("target disagrees" in issue for issue in issues))

    def test_accepts_only_explicitly_declared_cadence_runtime_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            policy = self.make_policy(Path(directory))
            self.populate_allowed_layout(policy)
            cadence = Path(policy["cadence_root"])
            runtime_roots = [cadence / ".cadence", cadence / "logs_user"]
            for root in runtime_roots:
                root.mkdir()
                (root / "runtime.log").write_text("runtime state\n", encoding="utf-8")
            policy["cadence_runtime_roots"] = [str(root) for root in runtime_roots]
            runtime_file = cadence / "virtuoso_start.log"
            runtime_file.write_text("session log\n", encoding="utf-8")
            policy["cadence_runtime_files"] = [str(runtime_file)]
            self.assertEqual(MODULE.check_storage_layout(policy), [])

            (cadence / "misc").mkdir()
            issues = MODULE.check_storage_layout(policy)
            self.assertTrue(any("misc" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
