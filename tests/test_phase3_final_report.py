"""Verify traceability, figure resolution, and report source consistency."""

import csv
import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from phase3.final_report import DPI, REQUIREMENTS, RESULTS, generate_report
from phase3.final_report_data import METHODS, check_pool_traffic, load_report_data


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class FinalReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.output = Path(temporary.name)
        source_manifest = json.loads((RESULTS / "phase3/pool_scenarios/manifest.json").read_text(encoding="utf-8"))
        active_hours = {source_manifest["modeled_peak"]["hour"], source_manifest["designated_reference_hour"]}
        stale_hour = next(hour for hour in range(24) if f"{hour:02d}:00" not in active_hours)
        cls.stale = cls.output / f"baseline/scenario_loads_{stale_hour:02d}00.png"
        cls.stale.parent.mkdir()
        cls.stale.write_bytes(b"Obsolete reference-hour figure from a previous report")
        cls.manifest = generate_report(RESULTS, cls.output)

    def test_all_artifacts_are_inventory_linked_and_rendered(self):
        inventory = {item["path"]: item for item in self.manifest["artifacts"]}
        actual = {file.relative_to(self.output).as_posix() for file in self.output.rglob("*") if file.is_file()}
        self.assertEqual(set(inventory), actual)
        self.assertFalse(self.stale.exists())
        self.assertEqual(json.loads((self.output / "manifest.json").read_text(encoding="utf-8")), self.manifest)
        checklist = read_rows(self.output / "tables/reporting_checklist.csv")
        self.assertEqual({row["requirement_id"] for row in checklist}, REQUIREMENTS.keys())
        for row in checklist:
            self.assertTrue(row["artifact_paths"])
            for path in row["artifact_paths"].split(" | "):
                self.assertIn(row["requirement_id"], inventory[path]["requirements"])
        figures = [name for name in actual if name.endswith(".png")]
        distinct_hours = len({self.manifest["reference_hour"], self.manifest["modeled_peak"]})
        self.assertEqual(len(figures), 23 + distinct_hours)
        report = (self.output / "engineering_summary.md").read_text(encoding="utf-8")
        for name in figures:
            with Image.open(self.output / name) as figure:
                self.assertAlmostEqual(figure.info["dpi"][0], DPI, places=1)
                self.assertGreater(figure.width, 1600)
                self.assertGreater(figure.height, 1000)
            self.assertIn(f"]({name})", report)

    def test_numeric_outputs_cover_all_methods_layouts_and_required_hours(self):
        distances = Counter()
        for row in read_rows(self.output / "tables/assigned_link_distance_histograms.csv"):
            distances[row["layout"], row["method"]] += int(row["assigned_rrhs"])
        self.assertEqual(len(distances), 9)
        self.assertEqual(set(distances.values()), {1220})
        expected_pairs = {("08:00", "15:00"), ("08:00", "21:00"), ("15:00", "21:00")}
        changes = read_rows(self.output / "tables/hourly_assignment_changes.csv")
        for layout in ("few", "normal", "many"):
            selected = [row for row in changes if row["layout"] == layout]
            self.assertTrue(expected_pairs <= {(row["from_hour"], row["to_hour"]) for row in selected})
            self.assertTrue(all(int(r["changed_rrhs"]) + int(r["unchanged_rrhs"]) == 1220 for r in selected))
        cross = read_rows(self.output / "tables/cross_layout_comparison.csv")
        self.assertEqual({(r["k"], r["method"]) for r in cross}, {(k, method) for k in ("20", "35", "50") for method in METHODS})
        self.assertTrue(all(float(r["coverage_percent"]) == 100 and float(r["load_residual_mbph"]) == 0 for r in cross))

    def test_fixed_load_validator_detects_a_reroute_that_preserves_total_demand(self):
        profiles = {"r1": "residential", "r2": "office"}
        curves = {("residential", "08:00"): 100, ("office", "08:00"): 200}
        mapping = {"r1": "A", "r2": "B"}
        rows = {"A": {"rrh_count": 1, "load_mbph": 200}, "B": {"rrh_count": 1, "load_mbph": 100}}
        with self.assertRaisesRegex(ValueError, "do not reproduce assignments"):
            check_pool_traffic(mapping, rows, ("A", "B"), profiles, curves, "existing_mix", "08:00", 300)

    def test_daily_mean_uses_fixed_loads_under_all_three_methods(self):
        _, _, _, layouts, _, _ = load_report_data(RESULTS)
        for row in read_rows(self.output / "tables/mean_hourly_pool_loads.csv"):
            fixed = layouts[row["layout"]].fixed
            values = [float(rec["load_mbph"]) for (method, _, pool), rec in fixed.items()
                      if method == row["method"] and pool == row["pool_id"]]
            self.assertEqual(len(values), 24)
            self.assertAlmostEqual(float(row["mean_hourly_load_mbph"]), sum(values) / 24)


if __name__ == "__main__":
    unittest.main()
