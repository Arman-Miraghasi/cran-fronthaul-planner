"""Verify site coverage and the numerical experiment on the frozen scenario."""

import csv
import json
import unittest
from collections import Counter, defaultdict
from itertools import combinations
from math import asin, cos, fsum, radians, sin, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from traffic_planning import TRAFFIC_CONFIG
from traffic_planning.assignment import Connection, balance_rrh_counts, balance_traffic_load
from traffic_planning.pool_scenarios import BASELINE, export_pool_scenarios
from traffic_planning.traffic import HOURS, hour_label, load_traffic_model, read_traffic_rrhs
from select_bbu_pools import candidate_indices, farthest_first
from settings import EARTH_RADIUS_KM, RRHS_FILE


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def point(row):
    return float(row["longitude"]), float(row["latitude"])


class PoolScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name)
        cls.output = cls.root / "first"
        cls.config = TRAFFIC_CONFIG
        cls.manifest = export_pool_scenarios(BASELINE, cls.config, cls.output)
        cls.rrhs = read_traffic_rrhs(BASELINE / RRHS_FILE)
        cls.model = load_traffic_model(cls.config)
        cls.directories = [cls.output / result["directory"] for result in cls.manifest["layouts"].values()]

    def test_exact_layouts_and_solver_certificate(self):
        sites = [[point(row) for row in rows(directory / "active_pools.csv")] for directory in self.directories]
        candidates = candidate_indices(self.rrhs)
        self.assertEqual(len(candidates), 819)
        coordinates = {self.rrhs[i].point for i in candidates}
        for selected, k in zip(sites, (20, 35, 50)):
            self.assertEqual(len(selected), k)
            self.assertEqual(len(set(selected)), k)
            self.assertLessEqual(set(selected), coordinates)
        saved_pools = {row["pool_id"]: point(row) for row in rows(BASELINE / "bbu_pools.csv") if row["is_active_final"] == "True"}
        self.assertEqual({row["pool_id"]: point(row) for row in rows(self.directories[1] / "active_pools.csv")}, saved_pools)
        _, selected, _, _ = next(farthest_first(self.rrhs, candidates, {50}))
        self.assertEqual(sites[2], [self.rrhs[index].point for index in selected])
        solver = self.manifest["layouts"]["few"]["solver"]
        self.assertEqual(solver["objective"], 20)
        if solver["optimality_certified"]:
            self.assertEqual(solver["status"], 0)
            self.assertAlmostEqual(solver["lower_bound"], 20)

    def test_all_edges_match_independent_geometry_and_normal_matches_saved(self):
        saved_edges = {(r["record_id"], r["pool_id"]) for r in rows(BASELINE / "feasible_links.csv") if r["stage"] == "final"}
        for directory in self.directories:
            pools = {r["pool_id"]: tuple(map(radians, point(r))) for r in rows(directory / "active_pools.csv")}
            exported = rows(directory / "feasible_links.csv")
            edges = {(r["record_id"], r["pool_id"]): r for r in exported}
            self.assertEqual(len(edges), len(exported))
            if directory.name.startswith("normal"):
                self.assertEqual(edges.keys(), saved_edges)
            valid = set()
            for rrh in self.rrhs:
                lon, lat = map(radians, rrh.point)
                for pool, (pool_lon, pool_lat) in pools.items():
                    distance = 2 * EARTH_RADIUS_KM * asin(sqrt(
                        sin((lat - pool_lat) / 2) ** 2 + cos(lat) * cos(pool_lat) * sin((lon - pool_lon) / 2) ** 2
                    ))
                    rtt = distance * 2e9 / 3e8
                    if distance <= 4.5 and rtt < 200:
                        key = (rrh.record_id, pool)
                        valid.add(key)
                        self.assertAlmostEqual(float(edges[key]["distance_km"]), distance)
                        self.assertAlmostEqual(float(edges[key]["round_trip_delay_us"]), rtt)
            self.assertEqual(edges.keys(), valid)
            self.assertEqual(len({rrh for rrh, _ in valid}), 1220)

    def test_all_methods_use_each_graph_and_match_baselines(self):
        old_delay = {r["record_id"]: r["pool_id"] for r in rows(BASELINE / "nearest_pool_assignments.csv") if r["stage"] == "final"}
        adoption = self.manifest["adoption"]["hour"]
        for directory in self.directories:
            pool_ids = [r["pool_id"] for r in rows(directory / "active_pools.csv")]
            options = defaultdict(list)
            for r in rows(directory / "feasible_links.csv"):
                options[r["record_id"]].append(Connection(r["pool_id"], float(r["distance_km"]), float(r["round_trip_delay_us"])))
            count = balance_rrh_counts(pool_ids, options)
            grouped = defaultdict(dict)
            for r in rows(directory / "rrh_assignments.csv"):
                key = (r["traffic_scenario"], r["hour"], r["method"])
                rrh = r["record_id"]
                self.assertNotIn(rrh, grouped[key])
                chosen = Connection(r["pool_id"], float(r["distance_km"]), float(r["round_trip_delay_us"]))
                self.assertIn(chosen, options[rrh])
                grouped[key][rrh] = chosen
            self.assertEqual(len(grouped), 9 * len(self.manifest["analysis_hours"]))
            for (scenario, hour, method), assignments in grouped.items():
                self.assertEqual(assignments.keys(), options.keys())
                if method == "count_balanced":
                    self.assertEqual(assignments, count)
                elif method == "traffic_balanced":
                    demand = {r.record_id: self.model.rrh_demand(r, int(hour[:2]), scenario) for r in self.rrhs}
                    self.assertEqual(assignments, balance_traffic_load(pool_ids, options, demand).assignments)
                elif directory.name.startswith("normal"):
                    self.assertEqual({rrh: link.pool_id for rrh, link in assignments.items()}, old_delay)
            adopted = {r["record_id"]: r["pool_id"] for r in rows(directory / "adopted_assignments.csv")}
            expected = grouped["existing_mix", adoption, "traffic_balanced"]
            self.assertEqual(adopted, {rrh: link.pool_id for rrh, link in expected.items()})
            pairs = rows(directory / "hourly_reassignment_counts.csv")
            self.assertEqual([(r["from_hour"], r["to_hour"]) for r in pairs], list(combinations(self.manifest["analysis_hours"], 2)))
            for row in pairs:
                a, b = [grouped["existing_mix", row[key], "traffic_balanced"] for key in ("from_hour", "to_hour")]
                self.assertEqual(int(row["changed_rrhs"]), sum(a[rrh].pool_id != b[rrh].pool_id for rrh in a))

    def test_daily_fixed_mapping_and_cross_scenario_metrics(self):
        network = self.model.network_demands(self.rrhs)["existing_mix"]
        peak = network.index(max(network))
        self.assertEqual(self.manifest["modeled_peak"]["hour"], hour_label(peak))
        self.assertEqual(self.manifest["modeled_peak"]["network_load_mbph"], network[peak])
        self.assertEqual(self.manifest["adoption"]["hour"], hour_label(self.model.adoption_hour(peak)))
        all_summaries = []
        for directory in self.directories:
            adopted = {r["record_id"]: r["pool_id"] for r in rows(directory / "adopted_assignments.csv")}
            fixed = rows(directory / "fixed_hourly_pool_loads.csv")
            for hour in HOURS:
                selected = [r for r in fixed if r["hour"] == hour_label(hour) and r["method"] == "traffic_balanced"]
                expected = defaultdict(list)
                for rrh in self.rrhs:
                    expected[adopted[rrh.record_id]].append(self.model.rrh_demand(rrh, hour))
                self.assertAlmostEqual(fsum(float(r["load_mbph"]) for r in selected), network[hour])
                for r in selected:
                    demands = expected[r["pool_id"]]
                    self.assertAlmostEqual(float(r["load_mbph"]), fsum(demands))
                    self.assertEqual(int(r["rrh_count"]), len(demands))
            summaries = rows(directory / "scenario_summary.csv")
            all_summaries.extend(summaries)
            loads = defaultdict(list)
            for row in rows(directory / "pool_snapshot_loads.csv"):
                loads[row["traffic_scenario"], row["hour"], row["method"]].append(float(row["load_mbph"]))
            for r in summaries:
                pool_loads = loads[r["traffic_scenario"], r["hour"], r["method"]]
                total = fsum(pool_loads)
                self.assertEqual((r["served_rrhs"], r["unserved_rrhs"]), ("1220", "0"))
                self.assertAlmostEqual(float(r["network_demand_mbph"]), total)
                self.assertAlmostEqual(float(r["load_residual_mbph"]), 0)
                fairness = total ** 2 / (len(pool_loads) * fsum(x * x for x in pool_loads)) if total else 1
                self.assertAlmostEqual(float(r["traffic_jain_fairness_index"]), fairness)
        self.assertEqual(rows(self.output / "cross_scenario_comparison.csv"), all_summaries)

    def test_repeat_run_is_identical(self):
        output = self.root / "second"
        repeated = export_pool_scenarios(BASELINE, self.config, output)
        self.assertEqual(json.loads((self.output / "manifest.json").read_text()), json.loads((output / "manifest.json").read_text()))
        self.assertEqual(repeated, self.manifest)
        self.assertEqual(
            {file.relative_to(self.output): file.read_bytes() for file in self.output.rglob("*.csv")},
            {file.relative_to(output): file.read_bytes() for file in output.rglob("*.csv")},
        )


if __name__ == "__main__":
    unittest.main()
