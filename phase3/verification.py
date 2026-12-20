"""Independently reconstruct the saved Phase 2 and Phase 3 numerical results."""

import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
from math import asin, ceil, cos, dist, floor, fsum, isclose, radians, sin, sqrt
from pathlib import Path

import yaml

from settings import CONFIG_FILE, PROCESSED_STATIONS_FILE, RESULTS_DIR

from . import PUBLISHED_FEW_SITES, TRAFFIC_CONFIG

RESULTS = RESULTS_DIR
HOURS = [f"{hour:02d}:00" for hour in range(24)]
METHODS = ("minimum_delay", "count_balanced", "traffic_balanced")
SCENARIOS = {"existing_mix": None, "all_residential": "residential", "all_office": "office"}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, strict=True))


def indexed(records, *fields):
    result = {}
    for row in records:
        values = tuple(row[field] for field in fields)
        key = values[0] if len(values) == 1 else values
        require(all(values) and key not in result, f"Duplicate or empty key: {values!r}")
        result[key] = row
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def close(actual, expected):
    return isclose(float(actual), float(expected), rel_tol=1e-9, abs_tol=1e-8)


def check_fields(row, expected, context):
    for field, value in expected.items():
        require(close(row[field], value), f"{context}: {field} is {row[field]}, expected {value}.")


def coordinates(row):
    return float(row["longitude"]), float(row["latitude"])


def unit_vector(point):
    lon, lat = map(radians, point)
    return cos(lat) * cos(lon), cos(lat) * sin(lon), sin(lat)


def great_circle(a, b, radius):
    return 2 * radius * asin(min(1.0, dist(a, b) / 2))


def feasible_graph(rrhs, pools, radius, parameters):
    station_vectors = {rrh: unit_vector(coordinates(row)) for rrh, row in rrhs.items()}
    pool_vectors = {pool: unit_vector(coordinates(row)) for pool, row in pools.items()}
    graph = {}
    for rrh, point in station_vectors.items():
        links = {}
        for pool, site in pool_vectors.items():
            km = great_circle(point, site, radius)
            us = (2 * km * 1000 / parameters["propagation_speed_m_per_s"]) * 1e6
            if km <= parameters["max_link_distance_km"] and us < parameters["max_round_trip_delay_us"]:
                links[pool] = km, us
        require(links, f"Uncovered RRH {rrh}.")
        graph[rrh] = links
    return graph


def check_edges(records, graph):
    actual = indexed(records, "record_id", "pool_id")
    require(actual.keys() == {(rrh, pool) for rrh, links in graph.items() for pool in links}, "Feasible graph differs from geometry.")
    for (rrh, pool), row in actual.items():
        km, us = graph[rrh][pool]
        check_fields(row, {"distance_km": km, "round_trip_delay_us": us}, (rrh, pool))


def nearest(graph):
    return {rrh: sorted(links, key=lambda pool: (links[pool][0], pool))[0] for rrh, links in graph.items()}


def replay(graph, weights, priority_by_demand):
    """Replay the stated greedy rules using Decimal weights and independent geometry."""
    forced = {rrh: next(iter(options)) for rrh, options in graph.items() if len(options) == 1}
    loads = Counter()
    for rrh, pool in forced.items():
        loads[pool] += weights[rrh]
    initial = loads.copy()
    chosen = dict(forced)
    flex = set(graph) - forced.keys()
    order = sorted(flex, key=lambda rrh: (len(graph[rrh]), -weights[rrh] if priority_by_demand else 0, rrh))
    for rrh in order:
        options = graph[rrh]
        projected = [(loads[pool] + weights[rrh], options[pool][0], pool) for pool in options]
        new_load, _, pool = sorted(projected)[0]
        chosen[rrh] = pool
        loads[pool] = new_load
    return chosen, initial


def farthest_prefix(candidates, radius, k):
    points = {rrh: coordinates(row) for rrh, row in candidates.items()}
    vectors = {rrh: unit_vector(point) for rrh, point in points.items()}
    center = unit_vector(tuple(fsum(point[i] for point in points.values()) / len(points) for i in (0, 1)))
    remaining = dict(vectors)
    seed = min(remaining, key=lambda rrh: (great_circle(remaining[rrh], center, radius), rrh))
    selected, separation = [], dict.fromkeys(remaining, float("inf"))
    for _ in range(k):
        vector = remaining.pop(seed)
        selected.append(seed)
        for rrh, point in remaining.items():
            separation[rrh] = min(separation[rrh], great_circle(point, vector, radius))
        seed = min(remaining, key=lambda rrh: (-separation[rrh], rrh))
    return selected


def cover_dual_certificate(candidates, radius, parameters):
    """Verify an integer-scaled fractional packing certificate for the cover lower bound."""
    import numpy as np
    from scipy.optimize import linprog
    from scipy.sparse import csc_matrix

    sites = sorted({coordinates(row) for row in candidates.values()})
    vectors = np.array([unit_vector(point) for point in sites])
    limit = min(parameters["max_link_distance_km"], parameters["max_round_trip_delay_us"] *
                parameters["propagation_speed_m_per_s"] / 2e9)
    # The default distance cap binds before the strict RTT cap.
    require(limit == parameters["max_link_distance_km"] and
            limit * 2e9 / parameters["propagation_speed_m_per_s"] < parameters["max_round_trip_delay_us"],
            "Independent certificate requires a binding inclusive distance cap.")
    # A slightly enlarged cover is conservative for the lower bound.
    chord_cap = 2 * sin((limit + 1e-8) / (2 * radius))
    incidence = csc_matrix(np.linalg.norm(vectors[:, None, :] - vectors[None, :, :], axis=2) <= chord_cap, dtype=np.int64)
    n = len(sites)
    lp = linprog(-np.ones(n), A_ub=incidence.T, b_ub=np.ones(n), method="highs", bounds=(0, None))
    require(lp.success, f"Independent LP failed: {lp.message}")
    scale = 100_000_000
    weights = np.array([floor(max(0.0, value) * scale) for value in lp.x], dtype=np.int64)
    max_site_weight = int(max(incidence.T @ weights))
    weight_sum = int(sum(weights))
    require(max_site_weight <= scale and weight_sum > 19 * scale, "The independent dual weights do not prove a 20-site lower bound.")
    return {
        "lp_objective": -lp.fun, "integer_weight_sum": weight_sum, "weight_denominator": scale,
        "maximum_site_weight_sum": max_site_weight, "certified_integer_lower_bound": ceil(weight_sum / scale),
        "conservative_distance_enlargement_km": 1e-8,
    }, [(lon, lat, int(weight)) for (lon, lat), weight in zip(sites, weights) if weight]


def aggregate(mapping, pools, demand):
    counts = Counter(mapping.values())
    loads = Counter()
    for rrh, pool in mapping.items():
        loads[pool] += demand[rrh]
    return ({pool: counts[pool] for pool in pools}, {pool: loads[pool] for pool in pools})


def distribution(values):
    values = tuple(map(float, values))
    center = fsum(values) / len(values)
    variance = fsum((value - center) ** 2 for value in values) / len(values)
    squares = fsum(value ** 2 for value in values)
    return min(values), max(values), center, sqrt(variance), sqrt(variance) / center if center else 0, (
        fsum(values) ** 2 / (len(values) * squares) if squares else 1
    )


def metrics(graph, mapping, baseline, pools, demand):
    counts, loads = aggregate(mapping, pools, demand)
    minimum, maximum, average, deviation, cv, jain = distribution(counts.values())
    load_min, load_max, load_avg, load_std, load_cv, load_jain = distribution(loads.values())
    chosen_distances = sorted(graph[rrh][pool][0] for rrh, pool in mapping.items())
    chosen_rtt = [graph[rrh][pool][1] for rrh, pool in mapping.items()]
    n = len(mapping)
    changes = sum(mapping[rrh] != baseline[rrh] for rrh in mapping)
    forced = Counter(next(iter(links)) for links in graph.values() if len(links) == 1)
    return {
        "rrh_count": n, "pool_count": len(pools), "coverage_percent": 100 * n / len(graph),
        "min_rrhs_per_pool": minimum, "max_rrhs_per_pool": maximum, "mean_rrhs_per_pool": average,
        "stddev_rrhs_per_pool": deviation, "coefficient_of_variation": cv, "rrh_count_jain_fairness_index": jain,
        "min_pool_load_mbph": load_min, "max_pool_load_mbph": load_max, "mean_pool_load_mbph": load_avg,
        "stddev_pool_load_mbph": load_std, "traffic_coefficient_of_variation": load_cv, "traffic_jain_fairness_index": load_jain,
        "mean_distance_km": fsum(chosen_distances) / n, "max_distance_km": chosen_distances[-1],
        "p95_distance_km": chosen_distances[ceil(0.95 * n) - 1],
        "mean_rtt_us": fsum(chosen_rtt) / n, "max_rtt_us": max(chosen_rtt),
        "reassigned_rrhs": changes, "reassigned_percent": 100 * changes / n,
        "forced_rrhs": sum(forced.values()), "rrhs_with_alternative": n - sum(forced.values()),
        "max_rrhs_losing_coverage_on_single_pool_failure": max(forced.values(), default=0),
        "feasible_links": sum(map(len, graph.values())), "served_rrhs": n, "unserved_rrhs": len(graph) - n,
        "total_pool_load_mbph": float(sum(loads.values())), "network_demand_mbph": float(sum(demand.values())),
        "load_residual_mbph": float(sum(loads.values()) - sum(demand.values())),
    }, counts, loads


def map_and_check(records, graph, reference, demand=None, baseline=None):
    exported = indexed(records, "record_id")
    require({rrh: row["pool_id"] for rrh, row in exported.items()} == reference, "Assignment differs from independent replay.")
    for rrh, row in exported.items():
        km, us = graph[rrh][row["pool_id"]]
        check_fields(row, {"distance_km": km, "round_trip_delay_us": us}, rrh)
        if demand is not None:
            require(Decimal(row["rrh_demand_mbph"]) == demand[rrh], f"Demand differs for {rrh}.")
        if baseline is not None:
            require(row["baseline_pool_id"] == baseline[rrh] and int(row["feasible_pool_count"]) == len(graph[rrh]) and
                    (row["is_forced"] == "True") == (len(graph[rrh]) == 1), f"Assignment annotations disagree for {rrh}.")
    return exported


def demand_grid(rrhs, configuration, stage2):
    require(configuration["unit"] == "MBph", "Unexpected configured traffic unit.")
    profiles = configuration["profiles"]
    require(set(profiles) == {"residential", "office", "mixed"} and all(len(v) == 24 for v in profiles.values()),
            "Invalid traffic profile dimensions.")
    profiles = {profile: [Decimal(str(value)) for value in series] for profile, series in profiles.items()}
    require(all(value.is_finite() and value >= 0 for series in profiles.values() for value in series), "Invalid traffic profile demand.")
    metadata = read_json(stage2 / "metadata.json")
    require(metadata["unit"] == "MBph" and metadata["rrh_profile_counts"] == Counter(row["traffic_profile"] for row in rrhs.values()),
            "Traffic metadata mismatch.")
    curve_rows = indexed(rows(stage2 / "hourly_profiles.csv"), "hour")
    totals_rows = indexed(rows(stage2 / "scenario_comparison.csv"), "hour")
    existing_rows = indexed(rows(stage2 / "hourly_network_loads.csv"), "hour")
    require(curve_rows.keys() == totals_rows.keys() == existing_rows.keys() == set(HOURS), "Incomplete 24-hour source files.")
    demand = {}
    for j, hour in enumerate(HOURS):
        check_fields(curve_rows[hour], {f"{profile}_mbph_per_rrh": values[j] for profile, values in profiles.items()}, hour)
        for scenario, override in SCENARIOS.items():
            snapshot = {rrh: profiles[override or row["traffic_profile"]][j] for rrh, row in rrhs.items()}
            demand[scenario, hour] = snapshot
            check_fields(totals_rows[hour], {f"{scenario}_mbph": sum(snapshot.values())}, (scenario, hour))
        check_fields(existing_rows[hour], {"total_network_load_mbph": sum(demand["existing_mix", hour].values())}, hour)
    peak = max(HOURS, key=lambda hour: sum(demand["existing_mix", hour].values()))
    return demand, peak


def check_pool_export(exported, counts, loads, context):
    require(exported.keys() == counts.keys(), f"Missing pools in {context}.")
    for pool in exported:
        check_fields(exported[pool], {"rrh_count": counts[pool], "load_mbph": loads[pool]}, (context, pool))


def check_hourly_changes(directory, plans, adoption):
    counts = indexed(rows(directory / "hourly_reassignment_counts.csv"), "from_hour", "to_hour")
    details = indexed(rows(directory / "hourly_reassignment_details.csv"), "from_hour", "to_hour", "record_id")
    require(counts.keys() == set(combinations(sorted(plans), 2)), "Missing hour pairs.")
    checked = 0
    for (first, second), row in counts.items():
        changed = 0
        for rrh, pool in plans[first].items():
            other = plans[second][rrh]
            detail = details[first, second, rrh]
            changed += pool != other
            checked += 1
            require((detail["from_pool_id"], detail["to_pool_id"], detail["changed_pool"]) ==
                    (pool, other, str(pool != other)), "Incorrect reassignment detail.")
        n = len(plans[first])
        require(row["includes_adopted_hour"] == str(adoption in (first, second)), "Incorrect adoption indicator.")
        check_fields(row, {"changed_rrhs": changed, "unchanged_rrhs": n - changed,
                           "changed_percent": 100 * changed / n}, (first, second))
    require(checked == len(details), "Unexpected reassignment details.")


def improvement_witness(graph, mapping, weights, loads):
    moves = []
    for rrh, source in mapping.items():
        demand = weights[rrh]
        for target in graph[rrh].keys() - {source}:
            change = 2 * demand * (loads[target] - loads[source] + demand)
            if change < 0:
                moves.append((change, rrh, source, target, demand))
    if not moves:
        return None
    delta, rrh, source, target, demand = min(moves)
    return {"record_id": rrh, "from_pool": source, "to_pool": target,
            "rrh_demand_mbph": float(demand), "change_in_sum_of_squared_loads": float(delta)}


def audit_layout(directory, graph, pools, demand, adoption, hours, report_histograms, report_daily):
    baseline = nearest(graph)
    count, _ = replay(graph, dict.fromkeys(graph, Decimal(1)), False)
    assignment_rows, pool_rows = defaultdict(list), defaultdict(list)
    for row in rows(directory / "rrh_assignments.csv"):
        assignment_rows[row["traffic_scenario"], row["hour"], row["method"]].append(row)
    for row in rows(directory / "pool_snapshot_loads.csv"):
        pool_rows[row["traffic_scenario"], row["hour"], row["method"]].append(row)
    summaries = indexed(rows(directory / "scenario_summary.csv"), "traffic_scenario", "hour", "method")
    required = {(scenario, hour, method) for scenario in SCENARIOS for hour in hours for method in METHODS}
    require(assignment_rows.keys() == pool_rows.keys() == summaries.keys() == required, "Unexpected layout snapshot keys.")
    fixed_rows = indexed(rows(directory / "fixed_hourly_pool_loads.csv"), "method", "hour", "pool_id")
    daily_rows = indexed(rows(directory / "daily_pool_load_summary.csv"), "method", "pool_id")
    require(len(fixed_rows) == 24 * len(pools) * len(METHODS) and len(daily_rows) == len(pools) * len(METHODS),
            "Incomplete fixed loads or daily pool statistics.")
    plans, initial_loads, audit_metrics, peak_data, daily_maximums = {}, {}, {}, {}, {}
    for scenario in SCENARIOS:
        for hour in hours:
            weights = demand[scenario, hour]
            balanced, initial = replay(graph, weights, True)
            plans[scenario, hour] = balanced
            initial_loads[scenario, hour] = initial
            for method, mapping in zip(METHODS, (baseline, count, balanced)):
                key = scenario, hour, method
                map_and_check(assignment_rows[key], graph, mapping, weights, baseline)
                values, counts, loads = metrics(graph, mapping, baseline, pools, weights)
                check_fields(summaries[key], values, key)
                check_pool_export(indexed(pool_rows[key], "pool_id"), counts, loads, key)
                audit_metrics[key] = values
                if (scenario, hour) == ("existing_mix", adoption):
                    peak_data[method] = values

    adopted = plans["existing_mix", adoption]
    adopted_rows = map_and_check(rows(directory / "adopted_assignments.csv"), graph, adopted, demand["existing_mix", adoption], baseline)
    require(all(row["adoption_hour"] == adoption for row in adopted_rows.values()), "Incorrect adoption hour.")
    witness = None
    for method, mapping in zip(METHODS, (baseline, count, adopted)):
        histogram = Counter(int(graph[rrh][pool][0]) for rrh, pool in mapping.items())
        require(report_histograms[method] == [histogram[i] for i in range(5)] and sum(histogram.values()) == len(graph),
                "Assigned-distance histogram disagrees.")
        daily = defaultdict(list)
        hourly_jain = []
        for hour in HOURS:
            counts, loads = aggregate(mapping, pools, demand["existing_mix", hour])
            check_pool_export({pool: fixed_rows[method, hour, pool] for pool in pools}, counts, loads, (method, hour))
            require(sum(loads.values()) == sum(demand["existing_mix", hour].values()), "Daily traffic was not conserved.")
            hourly_jain.append(distribution(loads.values())[-1])
            for pool, load in loads.items():
                daily[pool].append(load)
        for pool, loads in daily.items():
            minimum, maximum, avg, std, _, _ = distribution(loads)
            row = daily_rows[method, pool]
            check_fields(row, {"min_load_mbph": minimum, "max_load_mbph": maximum, "mean_load_mbph": avg,
                               "stddev_load_mbph": std}, (method, pool))
            require(row["peak_hour"] == HOURS[loads.index(max(loads))] and close(report_daily[method, pool], avg),
                    "Incorrect daily load summary or report mean.")
        daily_maximums[method] = {hour: float(max(loads[i] for loads in daily.values())) for i, hour in enumerate(HOURS)}
        check_fields(summaries["existing_mix", adoption, method], {
            "daily_max_pool_load_mbph": max(daily_maximums[method].values()),
            "daily_mean_hourly_traffic_jain": fsum(hourly_jain) / 24,
        }, method)
        if method == "traffic_balanced":
            traffic = demand["existing_mix", adoption]
            witness = improvement_witness(graph, mapping, traffic, aggregate(mapping, pools, traffic)[1])
    check_hourly_changes(directory, {hour: plans["existing_mix", hour] for hour in hours}, adoption)
    options = Counter(map(len, graph.values()))
    saved_options = {int(row["feasible_pool_count"]): int(row["rrh_count"])
                     for row in rows(directory / "feasible_option_distribution.csv")}
    require(options == saved_options, "Incorrect distribution of feasible options.")
    return baseline, count, peak_data, audit_metrics, daily_maximums, plans, initial_loads, witness


def audit_normal_stages(phase3, graph, pools, demand, audit, adoption):
    baseline, count, peak_data, audit_metrics, _, plans, forced_loads, _ = audit
    stage3 = phase3 / "count_balancing_k35"
    stage4 = phase3 / "traffic_balancing_k35"
    saved_count = map_and_check(rows(stage3 / "count_balanced_assignments.csv"), graph, count, baseline=baseline)
    for rrh, row in saved_count.items():
        require(row["reassigned"] == str(count[rrh] != baseline[rrh]), "Incorrect Stage 3 reassignment flag.")
        km, us = graph[rrh][baseline[rrh]]
        check_fields(row, {"baseline_distance_km": km, "baseline_rtt_us": us}, rrh)
    for row in rows(stage3 / "count_balancing_comparison.csv"):
        expected = peak_data[row["method"]]
        check_fields(row, {field: expected[field] for field in row if field in expected}, "Stage 3 metrics")
        check_fields(row, {"jain_fairness_index": expected["rrh_count_jain_fairness_index"]}, "Stage 3 Jain")
    check_pool_export(indexed(({
        "pool_id": row["pool_id"], "rrh_count": row["count_balanced_rrhs"], "load_mbph": row["count_balanced_rrhs"],
    } for row in rows(stage3 / "pool_rrh_counts.csv")), "pool_id"), *aggregate(count, pools, dict.fromkeys(graph, 1)), "Stage 3 counts")

    adopted = plans["existing_mix", adoption]
    map_and_check(rows(stage4 / "adopted_traffic_assignments.csv"), graph, adopted, demand["existing_mix", adoption], baseline)
    snapshots = defaultdict(list)
    for filename in ("hourly_traffic_assignments.csv", "homogeneous_traffic_assignments.csv"):
        for row in rows(stage4 / filename):
            snapshots[row.get("scenario", "existing_mix"), row["hour"]].append(row)
    for key, records in snapshots.items():
        map_and_check(records, graph, plans[key], demand[key], baseline)
    check_hourly_changes(stage4, {hour: plans["existing_mix", hour] for scenario, hour in snapshots if scenario == "existing_mix"}, adoption)
    initial = indexed(rows(stage4 / "mandatory_pool_loads.csv"), "scenario", "hour", "pool_id")
    require(initial.keys() == {(*key, pool) for key in snapshots for pool in pools}, "Incomplete Stage 4 forced loads.")
    forced_counts = Counter(next(iter(options)) for options in graph.values() if len(options) == 1)
    for (scenario, hour, pool), row in initial.items():
        check_fields(row, {"forced_rrhs": forced_counts[pool],
                           "initial_load_mbph": forced_loads[scenario, hour][pool]}, (scenario, hour, pool))
    fixed = indexed(rows(stage4 / "fixed_adopted_hourly_loads.csv"), "hour", "pool_id")
    require(len(fixed) == 24 * len(pools), "Incomplete Stage 4 fixed loads.")
    for hour in HOURS:
        check_pool_export({pool: fixed[hour, pool] for pool in pools}, *aggregate(adopted, pools, demand["existing_mix", hour]), hour)
    for row in rows(stage4 / "traffic_balancing_summary.csv"):
        expected = audit_metrics[row["scenario"], row["hour"], row["method"]]
        check_fields(row, {field: expected[field] for field in row if field in expected}, "Stage 4 metrics")


def audit(results=RESULTS, *, processed=PROCESSED_STATIONS_FILE, traffic=TRAFFIC_CONFIG):
    phase3 = results / "phase3"
    config = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    traffic_config = yaml.safe_load(traffic.read_text(encoding="utf-8"))
    parameters, radius = config["min_delay"], config["model"]["earth_radius_km"]
    baseline_dir = results / "min_delay_from_30"
    rrhs = indexed(rows(baseline_dir / "scenario_rrhs.csv"), "record_id")
    processed = indexed(rows(processed), "record_id")
    require(processed.keys() == rrhs.keys() and all(all(processed[key][field] == value for field, value in row.items())
                                                   for key, row in rrhs.items()), "Frozen processed dataset disagrees.")
    preferred = {}
    for rrh, row in sorted(rrhs.items(), key=lambda item: (item[1]["is_synthetic"] == "True", item[0])):
        preferred.setdefault(coordinates(row), rrh)
    candidates = {rrh: rrhs[rrh] for rrh in sorted(preferred.values())}
    demand, peak = demand_grid(rrhs, traffic_config, phase3 / "traffic_model")
    reference = HOURS[traffic_config["reference_hour"]["designated_hour"]]
    policy = traffic_config.get("traffic_balancing", {}).get("adoption_policy", "modeled_peak")
    adoption = reference if policy == "designated_reference" else peak
    hours = sorted({"08:00", "15:00", "21:00", peak, reference, adoption})
    experiment = phase3 / "pool_scenarios"
    manifest = read_json(experiment / "manifest.json")
    require(manifest["inputs"]["traffic_config"] == traffic_config and manifest["unit"] == "MBph" and
            manifest["analysis_hours"] == hours and manifest["modeled_peak"]["hour"] == peak and
            manifest["adoption"]["hour"] == adoption and manifest["designated_reference_hour"] == reference,
            "Scenario manifest disagrees with independently reconstructed hours or demand configuration.")
    for name, digest in manifest["inputs"]["baseline_sha256"].items():
        require(sha256((baseline_dir / name).read_bytes()).hexdigest() == digest, f"Baseline digest mismatch for {name}.")
    prefix = farthest_prefix(candidates, radius, 50)
    p2 = {}
    for start in (30, 40):
        directory = results / f"min_delay_from_{start}"
        require(indexed(rows(directory / "scenario_rrhs.csv"), "record_id") == rrhs, "Phase 2 study populations differ.")
        pools = indexed((row for row in rows(directory / "bbu_pools.csv") if row["is_active_final"] == "True"), "pool_id")
        require([row["candidate_record_id"] for row in pools.values()] == prefix[:len(pools)], "Phase 2 pool prefix differs.")
        graph = feasible_graph(rrhs, pools, radius, parameters)
        check_edges((row for row in rows(directory / "feasible_links.csv") if row["stage"] == "final"), graph)
        assignment = nearest(graph)
        mapped = map_and_check((row for row in rows(directory / "nearest_pool_assignments.csv") if row["stage"] == "final"), graph, assignment)
        require(all(row["status"] == "served" for row in mapped.values()), "Phase 2 saved coverage has unserved RRHs.")
        p2[str(start)] = metrics(graph, assignment, assignment, pools, demand["existing_mix", peak])[0]
    baseline_pools = pools
    certificate, weights = cover_dual_certificate(candidates, radius, parameters)
    report = phase3 / "final_report/tables"
    histogram = indexed(rows(report / "assigned_link_distance_histograms.csv"), "layout", "method", "distance_interval_km")
    daily = indexed(rows(report / "mean_hourly_pool_loads.csv"), "layout", "method", "pool_id")
    comparisons = indexed(rows(report / "cross_layout_comparison.csv"), "layout", "method")
    cases = {}
    for name, count in (("few", 20), ("normal", 35), ("many", 50)):
        directory = experiment / manifest["layouts"][name]["directory"]
        pools = indexed(rows(directory / "active_pools.csv"), "pool_id")
        require(len(pools) == len({coordinates(row) for row in pools.values()}) == count and all(
            preferred.get(coordinates(row)) == row["candidate_record_id"] for row in pools.values()), "Invalid active site set.")
        placements = manifest["layouts"][name]
        site_ids = [row["candidate_record_id"] for row in pools.values()]
        require(placements["selected_sites"] == [
            {"pool_id": pool, "candidate_record_id": row["candidate_record_id"]} for pool, row in pools.items()
        ], "Site manifest differs from the exported layout.")
        if name == "few" and placements["placement"] == "fixed_candidate_sites":
            require(site_ids == PUBLISHED_FEW_SITES.read_text(encoding="utf-8").splitlines(),
                    "FEW changed the published candidate selection.")
        if name == "normal":
            require(all(coordinates(row) == coordinates(baseline_pools[pool]) and row["candidate_record_id"] ==
                        baseline_pools[pool]["candidate_record_id"] for pool, row in pools.items()), "NORMAL changed Phase 2 sites.")
        elif name == "many":
            require([row["candidate_record_id"] for row in pools.values()] == prefix, "MANY changed the farthest-first prefix.")
        graph = feasible_graph(rrhs, pools, radius, parameters)
        check_edges(rows(directory / "feasible_links.csv"), graph)
        hist = {method: [int(histogram[name, method, interval]["assigned_rrhs"])
                         for interval in ("[0, 1)", "[1, 2)", "[2, 3)", "[3, 4)", "[4, 5]")] for method in METHODS}
        mean_load = {(method, pool): daily[name, method, pool]["mean_hourly_load_mbph"] for method in METHODS for pool in pools}
        checked = audit_layout(directory, graph, pools, demand, adoption, hours, hist, mean_load)
        if name == "normal":
            audit_normal_stages(phase3, graph, pools, demand, checked, adoption)
        peak_metrics, daily_maximums = checked[2], checked[4]
        for method, values in peak_metrics.items():
            check_fields(comparisons[name, method], {**values, "peak_max_pool_load_mbph": daily_maximums[method][peak],
                         "alternative_percent": 100 * values["rrhs_with_alternative"] / len(rrhs)}, name)
        cases[name] = {"k": count, "peak_metrics": peak_metrics, "single_move_improvement_witness": checked[-1]}

    solver = manifest["layouts"]["few"]["solver"]
    require(certificate["certified_integer_lower_bound"] == cases["few"]["k"],
            "Installed layout size differs from the independently certified bound.")
    if solver is not None:
        require(solver["status"] == 0 and close(solver["solver_objective"], 20) and
                close(solver["lower_bound"], 20) and close(solver["relative_gap"], 0),
                "Saved optimal cover solver status disagrees with the certificate.")
    return {
        "rrh_count": len(rrhs), "candidate_site_count": len(candidates), "reference_hour": reference, "modeled_peak_hour": peak,
        "adopted_hour": adoption, "peak_network_load_mbph": float(sum(demand["existing_mix", peak].values())),
        "phase2": p2, "cases": cases, "cover_solver": solver, "independent_cover_certificate": certificate,
        "stage5_assignment_rows_checked": len(cases) * len(hours) * len(SCENARIOS) * len(METHODS) * len(rrhs),
    }, weights


def verify(results=RESULTS, *, processed=PROCESSED_STATIONS_FILE, traffic=TRAFFIC_CONFIG):
    result, weights = audit(results, processed=processed, traffic=traffic)
    output = results / "phase3" / "verification"
    output.mkdir(parents=True, exist_ok=True)
    (output / "independent_numerical_results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (output / "site_cover_dual_certificate.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("longitude", "latitude", "weight_numerator"))
        writer.writerows(weights)
    print(f"Verified {result['stage5_assignment_rows_checked']:,} Stage 5 assignment rows and the K=20 cover certificate.")


    return result


if __name__ == "__main__":
    verify()
