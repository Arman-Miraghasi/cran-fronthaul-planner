"""Verify Stage 4 greedy decisions and the fixed K=35 traffic experiment."""

import csv
import json
import unittest
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import replace
from itertools import combinations
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from traffic_planning import TRAFFIC_CONFIG
from traffic_planning.assignment import Connection, balance_rrh_counts, balance_traffic_load
from traffic_planning.layouts import load_k35_layout
from traffic_planning.metrics import changed_rrh_ids, pool_traffic_loads, summarize_traffic
from traffic_planning.traffic import COMPARISON_HOURS, HOURS, find_peak_hour, hour_label, load_traffic_model, read_traffic_rrhs
from traffic_planning.traffic_balancing import BASELINE, export_traffic_balancing, prepare_demand
from settings import RRHS_FILE


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class TrafficAssignmentTests(unittest.TestCase):
    a = Connection("A", 1, 20 / 3)
    b = Connection("B", 2, 40 / 3)
    c = Connection("C", 3, 20)

    def test_fewer_options_before_larger_demand(self):
        graph = {"A-three": (self.a, self.b, self.c), "Z-two": (self.a, self.b)}
        result = balance_traffic_load(("A", "B", "C"), graph, {"A-three": 100, "Z-two": 1})
        self.assertEqual(result.assignments, {"Z-two": self.a, "A-three": self.b})

    def test_mandatory_loads_then_larger_demand_and_immediate_updates(self):
        graph = {
            "A-flex-small": (self.a, self.b), "Z-flex-large": (self.a, self.b),
            "A-forced": (self.a,), "B-forced": (self.b,),
        }
        demand = {"A-flex-small": 7, "Z-flex-large": 12, "A-forced": 10, "B-forced": 2}
        result = balance_traffic_load(("A", "B", "C"), graph, demand)
        self.assertEqual(result.mandatory_loads_mbph, {"A": 10, "B": 2, "C": 0})
        self.assertEqual(result.assignments, {
            "A-forced": self.a, "B-forced": self.b, "Z-flex-large": self.b, "A-flex-small": self.a,
        })
        loads = pool_traffic_loads(("A", "B", "C"), result.assignments, demand)
        self.assertEqual(loads, {"A": 17, "B": 14, "C": 0})
        self.assertEqual(summarize_traffic(loads, 31)["load_residual_mbph"], 0)

    def test_decimal_load_ties_use_distance_and_pool_id(self):
        a_short = self.a
        b_short = Connection("B", 0.5, 10 / 3)
        mandatory = {"f1": (a_short,), "f2": (a_short,), "f3": (b_short,)}
        graph = {**mandatory, "flex": (a_short, b_short)}
        demands = {"f1": 0.1, "f2": 0.2, "f3": 0.3, "flex": 1}
        self.assertEqual(balance_traffic_load(("B", "A"), graph, demands).assignments["flex"], b_short)
        b_equal = Connection("B", 1, 20 / 3)
        graph = {"z": (b_equal, a_short), "a": (b_equal, a_short)}
        demands = {"a": 1, "z": 1}
        expected = {"a": a_short, "z": b_equal}
        self.assertEqual(balance_traffic_load(("B", "A"), graph, demands).assignments, expected)
        self.assertEqual(balance_traffic_load(("A", "B"), dict(reversed(tuple(graph.items()))), demands).assignments, expected)

    def test_zero_demand_and_invalid_demand(self):
        graph = {"r": (self.b, self.a)}
        result = balance_traffic_load(("A", "B"), graph, {"r": 0})
        self.assertEqual(result.assignments, {"r": self.a})
        summary = summarize_traffic(pool_traffic_loads(("A", "B"), result.assignments, {"r": 0}), 0)
        self.assertEqual(summary["traffic_jain_fairness_index"], 1.0)
        self.assertEqual(summary["traffic_coefficient_of_variation"], 0.0)
        self.assertEqual(summary["total_pool_load_mbph"], 0.0)
        with self.assertRaisesRegex(ValueError, "exactly the RRHs"):
            balance_traffic_load(("A", "B"), graph, {})
        with self.assertRaisesRegex(ValueError, "finite and nonnegative"):
            balance_traffic_load(("A", "B"), graph, {"r": float("nan")})
        with self.assertRaisesRegex(ValueError, "does not match"):
            summarize_traffic({"A": 0, "B": 1}, 2)

    def test_reassignment_uses_id_and_pool_only(self):
        before = {"one": self.a, "two": self.b, "three": self.c}
        after = {"three": self.b, "one": Connection("A", 0, 0), "two": self.a}
        self.assertEqual(changed_rrh_ids(before, after), {"two", "three"})
        with self.assertRaisesRegex(ValueError, "same RRHs"):
            changed_rrh_ids(before, {"one": self.a})


class TrafficBalancingRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.temp = Path(directory.name)
        cls.output = cls.temp / "default"
        cls.config = TRAFFIC_CONFIG
        cls.model = load_traffic_model(cls.config)
        cls.layout = load_k35_layout(BASELINE)
        cls.rrhs = {rrh.record_id: rrh for rrh in read_traffic_rrhs(BASELINE / RRHS_FILE)}
        cls.metadata = export_traffic_balancing(BASELINE, cls.config, cls.output)

    def test_pool_scenarios_include_configured_reference_outside_required_hours(self):
        model = replace(self.model, designated_hour=12, adoption_policy="modeled_peak")
        demands, _, peak, adoption, hours = prepare_demand(model, self.rrhs.values(), homogeneous_all_hours=True)
        self.assertIn(12, hours)
        self.assertEqual(adoption, peak)
        self.assertTrue(all((scenario, 12) in demands for scenario in ("existing_mix", "all_residential", "all_office")))

    def test_modeled_peak_reference_hour_and_all_zero_override(self):
        expected = tuple(fsum(self.model.rrh_demand(rrh, hour) for rrh in self.rrhs.values()) for hour in HOURS)
        peak = expected.index(max(expected))
        self.assertEqual(self.metadata["modeled_peak"]["hour"], hour_label(peak))
        self.assertEqual(self.metadata["modeled_peak"]["network_demand_mbph"], expected[peak])
        self.assertEqual(self.metadata["adoption"]["hour"], hour_label(self.model.adoption_hour(peak)))
        self.assertEqual(self.metadata["designated_reference_hour"], hour_label(self.model.designated_hour))

        config = deepcopy(yaml.safe_load(self.config.read_text(encoding="utf-8")))
        config["profiles"] = {profile: [0] * 24 for profile in config["profiles"]}
        config["traffic_balancing"]["adoption_policy"] = "designated_reference"
        config["reference_hour"]["designated_hour"] = 12
        path = self.temp / "zero.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        zero_output = self.temp / "zero"
        metadata = export_traffic_balancing(BASELINE, path, zero_output)
        self.assertEqual(metadata["modeled_peak"]["hour"], "00:00")
        self.assertEqual(metadata["adoption"]["hour"], "12:00")
        self.assertEqual(metadata["analysis_hours"], ["00:00", "08:00", "12:00", "15:00", "21:00"])
        for row in read_rows(zero_output / "traffic_balancing_summary.csv"):
            self.assertEqual(float(row["total_pool_load_mbph"]), 0.0)
            self.assertEqual(float(row["traffic_jain_fairness_index"]), 1.0)

    def test_exported_assignments_cover_all_rrhs_on_feasible_links(self):
        required = {hour_label(hour) for hour in COMPARISON_HOURS}
        self.assertTrue(required.issubset(self.metadata["analysis_hours"]))
        cases = (
            ("hourly_traffic_assignments.csv", ("hour",)),
            ("adopted_traffic_assignments.csv", ("adoption_hour",)),
            ("homogeneous_traffic_assignments.csv", ("scenario", "hour")),
        )
        for filename, labels in cases:
            with self.subTest(filename=filename):
                rrhs_by_snapshot = defaultdict(set)
                for row in read_rows(self.output / filename):
                    rrh_id = row["record_id"]
                    key = tuple(row[label] for label in labels)
                    self.assertNotIn(rrh_id, rrhs_by_snapshot[key])
                    rrhs_by_snapshot[key].add(rrh_id)
                    options = self.layout.options_by_rrh[rrh_id]
                    link = next(link for link in options if link.pool_id == row["pool_id"])
                    self.assertEqual(float(row["distance_km"]), link.distance_km)
                    self.assertEqual(float(row["round_trip_delay_us"]), link.round_trip_delay_us)
                    self.assertLessEqual(link.distance_km, 4.5)
                    self.assertLess(link.round_trip_delay_us, 200)
                    self.assertEqual(row["is_forced"] == "True", len(options) == 1)
                    if len(options) == 1:
                        self.assertEqual(link, self.layout.nearest_assignments[rrh_id])
                self.assertEqual(len(rrhs_by_snapshot), (len(self.metadata["analysis_hours"]) if filename.startswith("hourly") else len(labels)))
                for ids in rrhs_by_snapshot.values():
                    self.assertEqual(ids, self.rrhs.keys())
                    self.assertEqual(len(ids), 1220)

    def test_mapping_is_fixed_and_load_is_conserved_for_all_24_hours(self):
        adopted_hour = self.metadata["adoption"]["hour"]
        adopted = {row["record_id"]: row["pool_id"] for row in read_rows(self.output / "adopted_traffic_assignments.csv")}
        theoretical = {
            row["record_id"]: row["pool_id"] for row in read_rows(self.output / "hourly_traffic_assignments.csv")
            if row["hour"] == adopted_hour
        }
        self.assertEqual(adopted, theoretical)
        by_hour_pool = {(row["hour"], row["pool_id"]): row for row in read_rows(self.output / "fixed_adopted_hourly_loads.csv")}
        self.assertEqual(len(by_hour_pool), 24 * 35)
        assigned_counts = Counter(adopted.values())
        for hour in HOURS:
            expected = Counter()
            for rrh, pool in adopted.items():
                expected[pool] += self.model.rrh_demand(self.rrhs[rrh], hour)
            for pool in self.layout.pool_ids:
                row = by_hour_pool[hour_label(hour), pool]
                self.assertAlmostEqual(float(row["load_mbph"]), expected[pool])
                self.assertEqual(int(row["rrh_count"]), assigned_counts[pool])

    def test_pairwise_counts_and_details_against_record_ids(self):
        maps = defaultdict(dict)
        for row in read_rows(self.output / "hourly_traffic_assignments.csv"):
            maps[row["hour"]][row["record_id"]] = row["pool_id"]
        expected_pairs = set(combinations(self.metadata["analysis_hours"], 2))
        summaries = {(row["from_hour"], row["to_hour"]): row for row in read_rows(self.output / "hourly_reassignment_counts.csv")}
        self.assertEqual(summaries.keys(), expected_pairs)
        counts = Counter()
        details = set()
        for row in read_rows(self.output / "hourly_reassignment_details.csv"):
            pair = row["from_hour"], row["to_hour"]
            record_id = row["record_id"]
            self.assertNotIn((*pair, record_id), details)
            details.add((*pair, record_id))
            before, after = (maps[hour][record_id] for hour in pair)
            self.assertEqual((row["from_pool_id"], row["to_pool_id"]), (before, after))
            self.assertEqual(row["changed_pool"] == "True", before != after)
            counts[pair] += before != after
        self.assertEqual(len(details), len(expected_pairs) * len(self.rrhs))
        for pair, row in summaries.items():
            self.assertEqual(int(row["changed_rrhs"]), counts[pair])
            self.assertEqual(int(row["unchanged_rrhs"]), len(self.rrhs) - counts[pair])
            self.assertEqual(float(row["changed_percent"]), 100 * counts[pair] / len(self.rrhs))
            self.assertEqual(row["includes_adopted_hour"] == "True", self.metadata["adoption"]["hour"] in pair)

    def test_scenario_loads_and_fairness_use_actual_demands(self):
        self.assertEqual(self.metadata["unit"], "MBph")
        adopted_hour = self.metadata["adoption"]["hour"]
        hour = int(adopted_hour[:2])
        count_balanced = balance_rrh_counts(self.layout.pool_ids, self.layout.options_by_rrh)
        homogeneous = defaultdict(dict)
        for row in read_rows(self.output / "homogeneous_traffic_assignments.csv"):
            rrh_id, scenario = row["record_id"], row["scenario"]
            demand = self.model.rrh_demand(self.rrhs[rrh_id], hour, scenario)
            self.assertEqual(row["hour"], adopted_hour)
            self.assertEqual(float(row["rrh_demand_mbph"]), demand)
            homogeneous[scenario][rrh_id] = row["pool_id"]
            # Equal positive demands reduce traffic balancing to the count rule.
            if demand > 0:
                self.assertEqual(row["pool_id"], count_balanced[rrh_id].pool_id)
        self.assertEqual(homogeneous.keys(), {"all_residential", "all_office"})

        pool_rows = defaultdict(list)
        for row in read_rows(self.output / "pool_traffic_comparison.csv"):
            pool_rows[row["scenario"], row["hour"], row["method"]].append(row)
        for row in read_rows(self.output / "traffic_balancing_summary.csv"):
            key = row["scenario"], row["hour"], row["method"]
            records = pool_rows[key]
            loads = [float(record["load_mbph"]) for record in records]
            rrh_counts = [int(record["rrh_count"]) for record in records]
            self.assertEqual(len(records), 35)
            self.assertEqual(sum(rrh_counts), 1220)
            if row["method"] in {"minimum_delay", "count_balanced"}:
                assignments = self.layout.nearest_assignments if row["method"] == "minimum_delay" else count_balanced
                counts_by_pool = Counter(link.pool_id for link in assignments.values())
                self.assertEqual(rrh_counts, [counts_by_pool[record["pool_id"]] for record in records])
            demand = fsum(self.model.rrh_demand(rrh, int(row["hour"][:2]), row["scenario"]) for rrh in self.rrhs.values())
            self.assertAlmostEqual(fsum(loads), demand)
            self.assertAlmostEqual(float(row["network_demand_mbph"]), demand)
            self.assertAlmostEqual(float(row["load_residual_mbph"]), 0.0)
            fairness = (fsum(loads) ** 2 / (35 * fsum(load ** 2 for load in loads))) if demand else 1
            self.assertAlmostEqual(float(row["traffic_jain_fairness_index"]), fairness)
            self.assertAlmostEqual(float(row["rrh_count_jain_fairness_index"]), 1220 ** 2 / (35 * sum(n ** 2 for n in rrh_counts)))

    def test_mandatory_state_and_identical_output_on_rerun(self):
        first = {file.name: file.read_bytes() for file in self.output.iterdir()}
        second_output = self.temp / "repeated"
        export_traffic_balancing(BASELINE, self.config, second_output)
        self.assertEqual(first, {file.name: file.read_bytes() for file in second_output.iterdir()})
        metadata = json.loads(first["traffic_balancing_metadata.json"])
        forced = {rrh: links[0].pool_id for rrh, links in self.layout.options_by_rrh.items() if len(links) == 1}
        counts = Counter(forced.values())
        for row in read_rows(self.output / "mandatory_pool_loads.csv"):
            pool = row["pool_id"]
            hour = int(row["hour"][:2])
            expected = fsum(
                self.model.rrh_demand(self.rrhs[rrh], hour, row["scenario"])
                for rrh, assigned_pool in forced.items() if assigned_pool == pool
            )
            self.assertEqual(int(row["forced_rrhs"]), counts[pool])
            self.assertAlmostEqual(float(row["initial_load_mbph"]), expected)
        self.assertEqual(metadata["feasible_link_count"], 1984)
        self.assertIsNone(metadata["algorithm"]["processing_capacity_limit"])


if __name__ == "__main__":
    unittest.main()
