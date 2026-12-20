"""Verify the count-balancing algorithm, baseline validation, and exports."""

import csv
import json
import shutil
import unittest
from collections import Counter
from pathlib import Path
from statistics import mean, pstdev
from tempfile import TemporaryDirectory

from select_bbu_pools import FEASIBLE_LINKS_FILE, fits_link_limits
from settings import ASSIGNMENTS_FILE, POOLS_FILE, RRHS_FILE

from traffic_planning.assignment import Connection, balance_rrh_counts
from traffic_planning.count_balancing import BASELINE, export_count_balancing
from traffic_planning.layouts import FixedLayout, load_final_layout
from traffic_planning.metrics import pool_counts, summarize_counts


def connection(pool_id, distance):
    return Connection(pool_id, distance, distance * 20 / 3)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


class CountBalancingTests(unittest.TestCase):
    def test_forced_counts_least_load_and_immediate_updates(self):
        near = connection("A", 1)
        far = connection("B", 2)
        graph = {"B-flex": (near, far), "Z-forced": (near,), "A-flex": (near, far)}
        assignments = balance_rrh_counts(("A", "B", "unused"), graph)
        self.assertEqual(assignments, {"Z-forced": near, "A-flex": far, "B-flex": near})
        self.assertEqual(pool_counts(("A", "B", "unused"), assignments), {"A": 2, "B": 1, "unused": 0})

    def test_rrhs_with_fewer_options_are_processed_first(self):
        near = connection("A", 1)
        second = connection("B", 2)
        third = connection("C", 3)
        graph = {"A-three": (near, second, third), "Z-two": (near, second)}
        self.assertEqual(balance_rrh_counts(("A", "B", "C"), graph), {"Z-two": near, "A-three": second})

    def test_ties_use_stable_ids_regardless_of_input_order(self):
        pool_a = connection("A", 1)
        pool_b = connection("B", 1)
        graph = {"rrh2": (pool_a, pool_b), "rrh1": (pool_b, pool_a)}
        reversed_graph = {rrh: options[::-1] for rrh, options in reversed(tuple(graph.items()))}
        expected = {"rrh1": pool_a, "rrh2": pool_b}
        self.assertEqual(balance_rrh_counts(("B", "A"), graph), expected)
        self.assertEqual(balance_rrh_counts(("A", "B"), reversed_graph), expected)

    def test_uncovered_rrh_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "has no feasible pool"):
            balance_rrh_counts(("A",), {"uncovered": ()})

    def test_metrics_include_all_active_pools_and_assigned_links(self):
        near = connection("A", 1)
        far = connection("B", 3)
        graph = {"forced": (near,), "flexible": (near, far)}
        layout = FixedLayout(("A", "B", "unused"), graph, {"forced": near, "flexible": near})
        assignments = balance_rrh_counts(layout.pool_ids, graph)
        counts = pool_counts(layout.pool_ids, assignments)
        summary = summarize_counts(layout, assignments, counts)
        self.assertEqual(summary["min_rrhs_per_pool"], 0)
        self.assertEqual(summary["max_rrhs_per_pool"], 1)
        self.assertEqual(summary["mean_rrhs_per_pool"], 2 / 3)
        self.assertAlmostEqual(summary["stddev_rrhs_per_pool"], (2 / 9) ** 0.5)
        self.assertAlmostEqual(summary["coefficient_of_variation"], 0.5 ** 0.5)
        self.assertEqual(summary["jain_fairness_index"], 2 / 3)
        self.assertEqual(summary["reassigned_rrhs"], 1)
        self.assertEqual(summary["reassigned_percent"], 50)
        self.assertEqual(summary["mean_distance_km"], 2)
        self.assertEqual(summary["max_distance_km"], 3)
        self.assertEqual(summary["p95_distance_km"], 3)
        self.assertAlmostEqual(summary["mean_rtt_us"], 40 / 3)
        self.assertEqual(summary["max_rtt_us"], 20)
        self.assertEqual(summary["forced_rrhs"], 1)


class SavedLayoutTests(unittest.TestCase):
    def test_saved_assignments_match_active_feasible_graph(self):
        layout = load_final_layout(BASELINE)
        self.assertEqual(len(layout.pool_ids), 35)
        self.assertEqual(len(layout.options_by_rrh), 1220)
        self.assertEqual(sum(map(len, layout.options_by_rrh.values())), 1984)
        balanced = balance_rrh_counts(layout.pool_ids, layout.options_by_rrh)
        self.assertEqual(balanced.keys(), layout.options_by_rrh.keys())
        self.assertEqual(sum(pool_counts(layout.pool_ids, balanced).values()), 1220)
        for rrh_id, link in balanced.items():
            options = layout.options_by_rrh[rrh_id]
            self.assertIn(link, options)
            self.assertTrue(fits_link_limits(link.distance_km, link.round_trip_delay_us))
            if len(options) == 1:
                self.assertEqual(link, layout.nearest_assignments[rrh_id])

    def test_corrupt_final_records_are_rejected(self):
        cases = (
            (RRHS_FILE, None, "duplicate", "Blank or duplicate record_id"),
            (POOLS_FILE, None, {"pool_id": ""}, "Blank or duplicate pool ID"),
            (FEASIBLE_LINKS_FILE, "final", "duplicate", "Duplicate or infeasible final link"),
            (FEASIBLE_LINKS_FILE, "final", "delete", "Missing final feasible link"),
            (FEASIBLE_LINKS_FILE, "final", {"round_trip_delay_us": "200"}, "Inconsistent link measurements"),
            (ASSIGNMENTS_FILE, "final", {"status": "unserved"}, "unknown, or unserved final assignment"),
        )
        with TemporaryDirectory() as directory:
            baseline = Path(directory)
            for name in (RRHS_FILE, POOLS_FILE, FEASIBLE_LINKS_FILE, ASSIGNMENTS_FILE):
                shutil.copyfile(BASELINE / name, baseline / name)
            for name, stage, change, error in cases:
                with self.subTest(file=name, change=change):
                    rows = read_csv(BASELINE / name)
                    headers = tuple(rows[0])
                    index = next(i for i, row in enumerate(rows) if stage is None or row["stage"] == stage)
                    if change == "duplicate":
                        rows.append(rows[index])
                    elif change == "delete":
                        rows.pop(index)
                    else:
                        rows[index].update(change)
                    with (baseline / name).open("w", encoding="utf-8", newline="") as handle:
                        writer = csv.DictWriter(handle, headers)
                        writer.writeheader()
                        writer.writerows(rows)
                    with self.assertRaisesRegex(ValueError, error):
                        load_final_layout(baseline)
                    shutil.copyfile(BASELINE / name, baseline / name)

    def test_outputs_are_complete_reproducible_and_consistent(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            export_count_balancing(BASELINE, output)
            first = {path.name: path.read_bytes() for path in output.iterdir()}
            export_count_balancing(BASELINE, output)
            self.assertEqual(first, {path.name: path.read_bytes() for path in output.iterdir()})
            self.assertEqual(set(first), {
                "count_balanced_assignments.csv", "pool_rrh_counts.csv", "count_balancing_comparison.csv",
                "count_balancing_metadata.json", "rrh_count_comparison.png",
            })
            self.assertTrue(first["rrh_count_comparison.png"].startswith(b"\x89PNG\r\n\x1a\n"))
            assigned = read_csv(output / "count_balanced_assignments.csv")
            self.assertEqual((len(assigned), len({row['record_id'] for row in assigned})), (1220, 1220))
            pools = read_csv(output / "pool_rrh_counts.csv")
            self.assertEqual(len(pools), 35)
            counts = Counter(row["pool_id"] for row in assigned)
            for row in pools:
                self.assertEqual(int(row["count_balanced_rrhs"]), counts[row["pool_id"]])
            self.assertEqual(sum(int(row["minimum_delay_rrhs"]) for row in pools), 1220)
            summary = read_csv(output / "count_balancing_comparison.csv")
            balanced = next(row for row in summary if row["method"] == "count_balanced")
            baseline = next(row for row in summary if row["method"] == "minimum_delay")
            loads = [int(row["count_balanced_rrhs"]) for row in pools]
            self.assertEqual(int(balanced["reassigned_rrhs"]), sum(row["reassigned"] == "True" for row in assigned))
            self.assertEqual(int(balanced["forced_rrhs"]), sum(row["is_forced"] == "True" for row in assigned))
            self.assertEqual(float(balanced["coverage_percent"]), 100)
            self.assertEqual(float(balanced["stddev_rrhs_per_pool"]), pstdev(loads))
            self.assertEqual(float(balanced["mean_distance_km"]), mean(float(row["distance_km"]) for row in assigned))
            self.assertGreater(float(balanced["jain_fairness_index"]), float(baseline["jain_fairness_index"]))
            metadata = json.loads(first["count_balancing_metadata.json"])
            self.assertEqual(metadata["active_pool_ids"], [row["pool_id"] for row in pools])


if __name__ == "__main__":
    unittest.main()
