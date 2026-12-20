"""Read and cross-check the saved results used by the traffic load report."""

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from math import fsum, isclose
from statistics import mean

from .metrics import summarize_traffic
from .traffic import COMPARISON_HOURS, HOURS, SCENARIOS, UNIT, hour_label
from .traffic_balancing import EXISTING_MIX, METHOD_LABELS

METHODS = tuple(METHOD_LABELS)
HOUR_LABELS = tuple(map(hour_label, HOURS))
LAYOUTS = {"few": 20, "normal": 35, "many": 50}
DISTANCE_BINS = ("[0, 1)", "[1, 2)", "[2, 3)", "[3, 4)", "[4, 5]")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def index_rows(rows, *keys):
    indexed = {}
    for row in rows:
        key = tuple(row[field] for field in keys)
        require(key not in indexed, f"Duplicate source key {key!r}.")
        indexed[key] = row
    return indexed


def matches(a, b):
    return isclose(float(a), float(b), rel_tol=1e-10, abs_tol=1e-9)


@dataclass
class LayoutData:
    pools: tuple
    snapshots: dict
    summaries: dict
    fixed: dict
    adopted: dict
    histograms: dict
    changes: list


class ReportInputs:
    def __init__(self, root):
        self.root = root
        self.hashes = {}

    def read(self, path):
        content = (self.root / path).read_bytes()
        self.hashes[path] = sha256(content).hexdigest()
        return content.decode("utf-8-sig")

    def csv(self, path):
        return list(csv.DictReader(self.read(path).splitlines(keepends=True), strict=True))

    def json(self, path):
        return json.loads(self.read(path))


def validate_layout(source, prefix, name, pools, hours, adoption, profiles, curves, totals, limits):
    expected_ids = set(profiles)
    edges = index_rows(source.csv(f"{prefix}/feasible_links.csv"), "record_id", "pool_id")
    require({rrh for rrh, _ in edges} == expected_ids and all(pool in pools for _, pool in edges),
            f"Invalid feasible graph identifiers in {name}.")
    option_counts = Counter(rrh for rrh, _ in edges)
    forced_by_pool = Counter(pool for rrh, pool in edges if option_counts[rrh] == 1)
    for edge in edges.values():
        require(0 <= float(edge["distance_km"]) <= limits["max_distance_km_inclusive"]
                and 0 <= float(edge["round_trip_delay_us"]) < limits["max_rtt_us_exclusive"],
                f"Feasible graph exceeds link limits in {name}.")
    assignments = defaultdict(dict)
    for row in source.csv(f"{prefix}/rrh_assignments.csv"):
        scenario, hour, method, rrh, pool = (row[key] for key in ("traffic_scenario", "hour", "method", "record_id", "pool_id"))
        key = (scenario, hour, method)
        require((rrh, pool) in edges and rrh not in assignments[key], f"Invalid assignment in {name}: {key}, {rrh}.")
        edge = edges[rrh, pool]
        require(all(matches(row[field], edge[field]) for field in ("distance_km", "round_trip_delay_us")),
                f"Assignment measurements disagree with the feasible graph in {name}.")
        demand = curves[SCENARIOS[scenario] or profiles[rrh], hour]
        require(matches(row["rrh_demand_mbph"], demand), f"Incorrect scenario demand in {name}.")
        assignments[key][rrh] = pool

    snapshots = index_rows(source.csv(f"{prefix}/pool_snapshot_loads.csv"), "traffic_scenario", "hour", "method", "pool_id")
    summaries = index_rows(source.csv(f"{prefix}/scenario_summary.csv"), "traffic_scenario", "hour", "method")
    expected = {(scenario, hour, method) for scenario in SCENARIOS for hour in hours for method in METHODS}
    require(assignments.keys() == summaries.keys() == expected and
            snapshots.keys() == {(*key, pool) for key in expected for pool in pools}, f"Incomplete snapshots in {name}.")
    fixed_maps = {method: assignments[EXISTING_MIX, adoption, method] for method in METHODS}
    for key, mapping in assignments.items():
        scenario, hour, method = key
        require(mapping.keys() == expected_ids, f"Incomplete assignment in {name}: {key}.")
        if method != "traffic_balanced":
            require(mapping == fixed_maps[method], f"Static assignment changes by hour or scenario in {name}.")
        pool_rows = {pool: snapshots[(*key, pool)] for pool in pools}
        check_pool_traffic(mapping, pool_rows, pools,
                           profiles, curves, scenario, hour, totals[scenario, hour])
        if method == "traffic_balanced" and scenario != EXISTING_MIX and totals[scenario, hour] > 0:
            require(mapping == fixed_maps["count_balanced"], f"Uniform positive demand disagrees with count balancing in {name}.")
        summary = summaries[key]
        require(matches(summary["network_demand_mbph"], totals[scenario, hour]) and
                matches(summary["load_residual_mbph"], 0) and int(summary["served_rrhs"]) == len(profiles)
                and int(summary["unserved_rrhs"]) == 0 and int(summary["pool_count"]) == len(pools)
                and int(summary["forced_rrhs"]) == sum(n == 1 for n in option_counts.values()),
                f"Inconsistent summary in {name}: {key}.")
        traffic_metrics = summarize_traffic({pool: float(row["load_mbph"]) for pool, row in pool_rows.items()}, totals[scenario, hour])
        counts = [int(row["rrh_count"]) for row in pool_rows.values()]
        links = [edges[rrh, pool] for rrh, pool in mapping.items()]
        calculated = {
            **traffic_metrics,
            "coverage_percent": 100,
            "rrh_count_jain_fairness_index": len(profiles) ** 2 / (len(pools) * sum(n ** 2 for n in counts)),
            "mean_distance_km": mean(float(link["distance_km"]) for link in links),
            "mean_rtt_us": mean(float(link["round_trip_delay_us"]) for link in links),
            "reassigned_rrhs": sum(pool != fixed_maps["minimum_delay"][rrh] for rrh, pool in mapping.items()),
            "rrhs_with_alternative": sum(n > 1 for n in option_counts.values()),
            "max_rrhs_losing_coverage_on_single_pool_failure": max(forced_by_pool.values(), default=0),
        }
        require(all(matches(summary[field], value) for field, value in calculated.items()), f"Incorrect metrics in {name}: {key}.")

    adopted_rows = index_rows(source.csv(f"{prefix}/adopted_assignments.csv"), "record_id")
    adopted = {rrh: row["pool_id"] for (rrh,), row in adopted_rows.items()}
    require(adopted == fixed_maps["traffic_balanced"] and
            all(row["adoption_hour"] == adoption for row in adopted_rows.values()), f"Wrong adoption snapshot in {name}.")
    fixed = index_rows(source.csv(f"{prefix}/fixed_hourly_pool_loads.csv"), "method", "hour", "pool_id")
    require(fixed.keys() == {(method, hour, pool) for method in METHODS for hour in HOUR_LABELS for pool in pools},
            f"Incomplete 24-hour fixed results in {name}.")
    histograms = {}
    for method, mapping in fixed_maps.items():
        for hour in HOUR_LABELS:
            check_pool_traffic(mapping, {pool: fixed[method, hour, pool] for pool in pools}, pools,
                               profiles, curves, EXISTING_MIX, hour, totals[EXISTING_MIX, hour])
        histogram = Counter(int(float(edges[rrh, pool]["distance_km"])) for rrh, pool in mapping.items())
        histograms[method] = [histogram[i] for i in range(len(DISTANCE_BINS))]
        require(sum(histograms[method]) == len(profiles), f"Incomplete assigned-distance histogram in {name}.")
    changes = source.csv(f"{prefix}/hourly_reassignment_counts.csv")
    require(index_rows(changes, "from_hour", "to_hour").keys() == set(combinations(hours, 2)),
            f"Incomplete hourly comparisons in {name}.")
    for row in changes:
        first, second = row["from_hour"], row["to_hour"]
        a, b = (assignments[EXISTING_MIX, hour, "traffic_balanced"] for hour in (first, second))
        changed = sum(a[rrh] != b[rrh] for rrh in a)
        require(int(row["changed_rrhs"]) == changed and int(row["unchanged_rrhs"]) == len(a) - changed and
                matches(row["changed_percent"], 100 * changed / len(a)) and
                (row["includes_adopted_hour"] == "True") == (adoption in (first, second)),
                f"Incorrect reassignment counts in {name}.")
    return LayoutData(pools, snapshots, summaries, fixed, adopted, histograms, changes)


def check_pool_traffic(mapping, rows, pools, profiles, curves, scenario, hour, total):
    expected = defaultdict(list)
    for rrh, pool in mapping.items():
        expected[pool].append(curves[SCENARIOS[scenario] or profiles[rrh], hour])
    require(all(int(rows[pool]["rrh_count"]) == len(expected[pool]) and
                matches(rows[pool]["load_mbph"], fsum(expected[pool])) for pool in pools)
            and matches(fsum(float(row["load_mbph"]) for row in rows.values()), total),
            f"Pool loads do not reproduce assignments and conserve network traffic at {hour}.")


def load_report_data(root):
    source = ReportInputs(root)
    manifest = source.json("traffic_planning/pool_scenarios/manifest.json")
    model = source.json("traffic_planning/traffic_model/metadata.json")
    traffic_balancing_metadata = source.json("traffic_planning/traffic_balancing_k35/traffic_balancing_metadata.json")
    require(manifest["unit"] == model["unit"] == traffic_balancing_metadata["unit"] == UNIT, "Inconsistent source traffic units.")
    peak, adoption = (manifest[key]["hour"] for key in ("modeled_peak", "adoption"))
    reference = manifest["designated_reference_hour"]
    hours = manifest["analysis_hours"]
    require(peak == model["modeled_peak"]["hour"] == traffic_balancing_metadata["modeled_peak"]["hour"]
            and adoption == traffic_balancing_metadata["adoption"]["hour"] and
            reference == model["reference_hour"]["designated"] == traffic_balancing_metadata["designated_reference_hour"]
            and {peak, adoption, reference, *map(hour_label, COMPARISON_HOURS)} <= set(hours),
            "Saved peak, adoption, reference, or analysis hours disagree.")
    profile_rows = index_rows(source.csv("traffic_planning/traffic_model/hourly_profiles.csv"), "hour")
    curves = {(profile, hour): float(profile_rows[hour,][f"{profile}_mbph_per_rrh"])
              for profile in model["profiles"] for hour in HOUR_LABELS}
    require(all([curves[profile, hour] for hour in HOUR_LABELS] == values for profile, values in model["profiles"].items())
            and model["profiles"] == manifest["inputs"]["traffic_config"]["profiles"], "Saved profiles disagree.")
    baseline = manifest["inputs"]["baseline_directory"]
    profile_source = f"{baseline}/scenario_rrhs.csv"
    profiles = {rrh: row["traffic_profile"] for (rrh,), row in index_rows(source.csv(profile_source), "record_id").items()}
    require(source.hashes[profile_source] == manifest["inputs"]["baseline_sha256"]["scenario_rrhs.csv"]
            and manifest["rrh_count"] == len(profiles) == 1220 and Counter(profiles.values()) == model["rrh_profile_counts"],
            "Saved RRH population or profile distribution disagrees.")
    totals = {(scenario, row["hour"]): float(row[f"{scenario}_mbph"])
              for row in source.csv("traffic_planning/traffic_model/scenario_comparison.csv") for scenario in SCENARIOS}
    network = index_rows(source.csv("traffic_planning/traffic_model/hourly_network_loads.csv"), "hour")
    require(len(totals) == len(HOUR_LABELS) * len(SCENARIOS) and all(
        matches(totals[scenario, hour], fsum(curves[SCENARIOS[scenario] or profile, hour] for profile in profiles.values()))
        for scenario in SCENARIOS for hour in HOUR_LABELS
    ) and all(matches(network[hour,]["total_network_load_mbph"], totals[EXISTING_MIX, hour]) for hour in HOUR_LABELS)
        and peak == max(HOUR_LABELS, key=lambda hour: totals[EXISTING_MIX, hour])
        and all(matches(value, totals[EXISTING_MIX, peak]) for value in (
            manifest["modeled_peak"]["network_load_mbph"], model["modeled_peak"]["load_mbph"],
            traffic_balancing_metadata["modeled_peak"]["network_demand_mbph"],
        )), "Saved network demand disagrees.")

    layouts = {}
    cross = index_rows(source.csv("traffic_planning/pool_scenarios/cross_scenario_comparison.csv"), "layout", "traffic_scenario", "hour", "method")
    for name, k in LAYOUTS.items():
        prefix = f"traffic_planning/pool_scenarios/{manifest['layouts'][name]['directory']}"
        pool_rows = source.csv(f"{prefix}/active_pools.csv")
        pools = tuple(row["pool_id"] for row in pool_rows)
        require(k == len(set(pools)) == len(pools) == manifest["layouts"][name]["k"]
                and pools == tuple(row["pool_id"] for row in manifest["layouts"][name]["selected_sites"]),
                f"Unexpected active pools in {name}.")
        item = validate_layout(source, prefix, name, pools, hours, adoption, profiles, curves, totals, manifest["constraints"])
        require(all(cross[(name, *key)] == row for key, row in item.summaries.items()), f"Cross-layout summary disagrees in {name}.")
        layouts[name] = item
    require(len(cross) == sum(len(item.summaries) for item in layouts.values()), "Unexpected cross-layout rows.")
    normal = layouts["normal"]
    counts = index_rows(source.csv("traffic_planning/count_balancing_k35/pool_rrh_counts.csv"), "pool_id")
    require(counts.keys() == {(pool,) for pool in normal.pools} and all(
        counts[pool,][f"{method}_rrhs"] == normal.snapshots[EXISTING_MIX, adoption, method, pool]["rrh_count"]
        for method in METHODS[:2] for pool in normal.pools
    ), "K=35 pool counts disagree with the count-balancing results.")
    adopted = index_rows(source.csv("traffic_planning/traffic_balancing_k35/adopted_traffic_assignments.csv"), "record_id")
    require(normal.adopted == {rrh: row["pool_id"] for (rrh,), row in adopted.items()}, "K=35 adopted mapping disagrees with the traffic-balancing results.")
    old_fixed = index_rows(source.csv("traffic_planning/traffic_balancing_k35/fixed_adopted_hourly_loads.csv"), "hour", "pool_id")
    require(old_fixed.keys() == {(hour, pool) for hour in HOUR_LABELS for pool in normal.pools} and all(
        all(matches(row[field], normal.fixed["traffic_balanced", hour, pool][field]) for field in ("load_mbph", "rrh_count"))
        for (hour, pool), row in old_fixed.items()), "K=35 fixed loads disagree with the traffic-balancing results.")
    return source, manifest, model, layouts, curves, totals
