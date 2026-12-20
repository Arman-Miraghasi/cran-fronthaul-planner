"""Verify hourly demand, profile provenance, and reproducible traffic model exports."""

import csv
import json
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from traffic_planning import TRAFFIC_CONFIG
from traffic_planning.reporting import export_traffic_model
from traffic_planning.traffic import HOURS, find_peak_hour, load_traffic_model, read_traffic_rrhs
from settings import MIN_DELAY_RESULTS_DIR, RRHS_FILE


class TrafficModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config_path = TRAFFIC_CONFIG
        cls.config = yaml.safe_load(cls.config_path.read_text(encoding="utf-8"))
        cls.model = load_traffic_model(cls.config_path)
        cls.scenario_path = MIN_DELAY_RESULTS_DIR / RRHS_FILE
        cls.rrhs = read_traffic_rrhs(cls.scenario_path)

    def load_config(self, config):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.yaml"
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
            return load_traffic_model(path)

    def test_profile_hours_and_baseline_population(self):
        self.assertEqual(len(self.rrhs), 1220)
        self.assertEqual(
            Counter(rrh.traffic_profile for rrh in self.rrhs),
            {"residential": 249, "office": 379, "mixed": 592},
        )
        for profile, values in self.model.profiles.items():
            self.assertEqual(len(values), 24)
            self.assertEqual(values, tuple(self.config["profiles"][profile]))
        changed_config = deepcopy(self.config)
        changed_config["profiles"]["mixed"][0] = 123
        changed = self.load_config(changed_config)
        self.assertEqual(changed.profiles["mixed"][0], 123)
        self.assertEqual(changed.profiles["residential"], self.model.profiles["residential"])
        self.assertEqual(changed.profiles["office"], self.model.profiles["office"])

    def test_individual_demands_and_network_scenarios(self):
        network = self.model.network_demands(self.rrhs)
        for hour in HOURS:
            actual = [self.model.rrh_demand(rrh, hour) for rrh in self.rrhs]
            expected = [self.config["profiles"][rrh.traffic_profile][hour] for rrh in self.rrhs]
            self.assertEqual(actual, expected)
            self.assertEqual(network["existing_mix"][hour], sum(actual))
            for profile in ("residential", "office"):
                scenario = f"all_{profile}"
                per_rrh = self.config["profiles"][profile][hour]
                demands = [self.model.rrh_demand(rrh, hour, scenario) for rrh in self.rrhs]
                self.assertEqual(demands, [per_rrh] * len(self.rrhs))
                self.assertEqual(network[scenario][hour], len(self.rrhs) * per_rrh)

    def test_modeled_peak_reference_policy_and_ties(self):
        profiles = self.config["profiles"]
        expected = [
            249 * profiles["residential"][hour] + 379 * profiles["office"][hour]
            + 592 * profiles["mixed"][hour] for hour in HOURS
        ]
        modeled = self.model.network_demands(self.rrhs)["existing_mix"]
        peak = find_peak_hour(modeled)
        self.assertEqual(peak, expected.index(max(expected)))
        config = deepcopy(self.config)
        config["reference_hour"] = {"policy": "designated", "designated_hour": 15}
        self.assertEqual(self.load_config(config).reference_hour(17), 15)
        config["reference_hour"]["policy"] = "modeled_peak"
        self.assertEqual(self.load_config(config).reference_hour(17), 17)
        tied = [1] * 24
        tied[8] = tied[21] = 2
        self.assertEqual(find_peak_hour(tied), 8)
        self.assertEqual(find_peak_hour([0] * 24), 0)

    def test_invalid_curves_and_reference_hours_are_rejected(self):
        for value in (-1, float("nan"), float("inf"), -float("inf"), True, "10", None):
            with self.subTest(value=value):
                config = deepcopy(self.config)
                config["profiles"]["office"][8] = value
                with self.assertRaisesRegex(ValueError, "office at 08:00"):
                    self.load_config(config)
        for count in (23, 25):
            with self.subTest(count=count):
                config = deepcopy(self.config)
                config["profiles"]["mixed"] = [0] * count
                with self.assertRaisesRegex(ValueError, "exactly 24"):
                    self.load_config(config)
        config = deepcopy(self.config)
        config["profiles"]["unknown"] = config["profiles"].pop("mixed")
        with self.assertRaisesRegex(ValueError, "exactly residential, office, and mixed"):
            self.load_config(config)
        config = deepcopy(self.config)
        config["reference_hour"]["designated_hour"] = 24
        with self.assertRaisesRegex(ValueError, "Designated hour"):
            self.load_config(config)

    def test_missing_or_invalid_rrh_profile_is_rejected(self):
        cases = (
            ("record_id,longitude,latitude\nR1,2,41\n", "traffic_profile column"),
            ("record_id,longitude,latitude,traffic_profile\nR1,2,41,unknown\n", "Invalid traffic_profile"),
            ("record_id,longitude,latitude,traffic_profile\nR1,2,41,\n", "Invalid traffic_profile"),
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.csv"
            for content, error in cases:
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, error):
                        read_traffic_rrhs(path)

    def test_export_content_and_repeatability(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "traffic_model"
            export_traffic_model(self.model, self.scenario_path, output)
            first = {path.name: path.read_bytes() for path in output.iterdir()}
            export_traffic_model(self.model, self.scenario_path, output)
            self.assertEqual(first, {path.name: path.read_bytes() for path in output.iterdir()})
            self.assertEqual(set(first), {
                "hourly_profiles.csv", "hourly_network_loads.csv", "scenario_comparison.csv",
                "metadata.json", "traffic_profiles.png", "network_traffic.png",
            })
            self.assertTrue(first["traffic_profiles.png"].startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(first["network_traffic.png"].startswith(b"\x89PNG\r\n\x1a\n"))
            metadata = json.loads(first["metadata.json"])
            self.assertEqual(metadata["unit"], "MBph")
            self.assertEqual(metadata["curve_source"], self.config["curve_source"])
            network = self.model.network_demands(self.rrhs)
            peak = find_peak_hour(network["existing_mix"])
            self.assertEqual(metadata["modeled_peak"]["hour"], f"{peak:02d}:00")
            reference = self.model.reference_hour(peak)
            self.assertEqual(metadata["reference_hour"]["selected"], f"{reference:02d}:00")
            hours = [f"{hour:02d}:00" for hour in HOURS]
            tables = {}
            for name in ("hourly_profiles.csv", "hourly_network_loads.csv", "scenario_comparison.csv"):
                with (output / name).open(encoding="utf-8", newline="") as handle:
                    rows = list(csv.DictReader(handle))
                self.assertEqual([row["hour"] for row in rows], hours)
                tables[name] = rows
            for profile, values in self.model.profiles.items():
                profile_rows = tables["hourly_profiles.csv"]
                self.assertEqual([float(row[f"{profile}_mbph_per_rrh"]) for row in profile_rows], list(values))
            baseline = tables["hourly_network_loads.csv"]
            self.assertEqual([float(row["total_network_load_mbph"]) for row in baseline], list(network["existing_mix"]))
            self.assertEqual([row["hour"] for row in baseline if row["is_modeled_peak"] == "True"], [hours[peak]])
            self.assertEqual([row["hour"] for row in baseline if row["is_reference_hour"] == "True"], [hours[reference]])
            comparisons = tables["scenario_comparison.csv"]
            self.assertEqual(
                [row["hour"] for row in comparisons if row["is_comparison_hour"] == "True"],
                ["08:00", "15:00", "21:00"],
            )
            for scenario, totals in network.items():
                self.assertEqual([float(row[f"{scenario}_mbph"]) for row in comparisons], list(totals))


if __name__ == "__main__":
    unittest.main()
