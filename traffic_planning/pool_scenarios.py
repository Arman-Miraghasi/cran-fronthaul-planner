"""Run the FEW, NORMAL and MANY experiments with python -m traffic_planning.pool_scenarios."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean, pstdev
from tempfile import TemporaryDirectory

import yaml

from select_bbu_pools import FEASIBLE_LINKS_FILE, candidate_indices
from settings import (
    ASSIGNMENTS_FILE, CONFIG_FILE, DEFAULT_SEED, MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US,
    POOLS_FILE, PROJECT_DIR, PROPAGATION_SPEED_M_PER_S, RRHS_FILE,
)

from . import TRAFFIC_CONFIG, PUBLISHED_FEW_SITES
from .assignment import balance_rrh_counts, balance_traffic_load
from .count_balancing import BASELINE
from .layouts import make_pool_sites, build_fixed_layout, farthest_first_sites, load_k35_layout, minimum_cover_sites, saved_pool_sites
from .metrics import summarize_traffic
from .reporting import write_csv
from .traffic import COMPARISON_HOURS, HOURS, SCENARIOS, UNIT, hour_label, load_traffic_model, read_traffic_rrhs
from .traffic_balancing import (
    ASSIGNMENT_FIELDS, EXISTING_MIX, assignment_rows, evaluate_snapshot, fixed_load_rows,
    prepare_demand, write_hourly_changes,
)

OUTPUT_DIR = PROJECT_DIR / "results" / "traffic_planning" / "pool_scenarios"
SUMMARY_KEY = ("layout", "k", "traffic_scenario", "hour", "method")


def experiment_layouts(baseline, rrhs, few_site_file=None):
    normal = load_k35_layout(baseline)
    normal_sites = saved_pool_sites(baseline, normal)
    # Check distinct saved sites when reusing the original graph and pool IDs.
    if len({site.point for site in normal_sites}) != 35:
        raise ValueError("NORMAL must use 35 distinct locations.")
    if few_site_file is None:
        few_sites, solver = minimum_cover_sites(rrhs, 20)
        placement = "minimum_candidate_site_cover"
    else:
        # Keep the published pool order when the solver has several optimal covers.
        ids = few_site_file.read_text(encoding="utf-8").splitlines()
        records = {rrh.record_id: rrh for rrh in rrhs}
        if len(set(ids)) != 20 or len(ids) != 20 or not set(ids) <= records.keys():
            raise ValueError("Expected 20 distinct RRH candidate IDs for the fixed layout.")
        few_sites = make_pool_sites(records[key] for key in ids)
        solver = None
        placement = "fixed_candidate_sites"
    many_sites = farthest_first_sites(rrhs, 50)
    return (
        ("few", few_sites, build_fixed_layout(rrhs, few_sites), placement, solver),
        ("normal", normal_sites, normal, "saved_minimum_delay_layout", None),
        ("many", many_sites, build_fixed_layout(rrhs, many_sites), "fixed_farthest_first_prefix", None),
    )


def write_graph(output, sites, layout):
    forced = Counter(options[0].pool_id for options in layout.options_by_rrh.values() if len(options) == 1)
    distribution = Counter(map(len, layout.options_by_rrh.values()))
    write_csv(
        output / "active_pools.csv", ("pool_id", "candidate_record_id", "longitude", "latitude", "mandatory_rrhs"),
        ((site.pool_id, site.candidate_record_id, *site.point, forced[site.pool_id]) for site in sites),
    )
    write_csv(
        output / "feasible_links.csv", ("record_id", "pool_id", "distance_km", "round_trip_delay_us"),
        (
            (rrh_id, link.pool_id, link.distance_km, link.round_trip_delay_us)
            for rrh_id, options in layout.options_by_rrh.items() for link in options
        ),
    )
    write_csv(
        output / "feasible_option_distribution.csv", ("feasible_pool_count", "rrh_count"), sorted(distribution.items()),
    )
    return {
        "rrhs_with_alternative": len(layout.options_by_rrh) - distribution[1],
        "max_rrhs_losing_coverage_on_single_pool_failure": max(forced.values(), default=0),
        "feasible_links": sum(option_count * n for option_count, n in distribution.items()),
    }


def write_daily_loads(output, layout, methods, demands, network):
    hourly_rows, pool_rows = [], []
    method_stats = {}
    for method, assignments in methods.items():
        hourly = defaultdict(dict)
        daily = defaultdict(list)
        for hour, pool, load, count in fixed_load_rows(layout, assignments, demands, network):
            hourly_rows.append((method, hour, pool, load, count))
            hourly[hour][pool] = load
            daily[pool].append(load)
        for pool, loads in daily.items():
            peak = max(loads)
            pool_rows.append((method, pool, min(loads), mean(loads), peak, pstdev(loads), hour_label(loads.index(peak))))
        method_stats[method] = {
            "daily_max_pool_load_mbph": max(max(loads) for loads in daily.values()),
            "daily_mean_hourly_traffic_jain": mean(
                summarize_traffic(loads, network[index])["traffic_jain_fairness_index"]
                for index, loads in enumerate(hourly.values())
            ),
        }
    write_csv(output / "fixed_hourly_pool_loads.csv", ("method", "hour", "pool_id", "load_mbph", "rrh_count"), hourly_rows)
    write_csv(
        output / "daily_pool_load_summary.csv",
        ("method", "pool_id", "min_load_mbph", "mean_load_mbph", "max_load_mbph", "stddev_load_mbph", "peak_hour"),
        pool_rows,
    )
    return method_stats


def run_layout(output, name, sites, layout, demands, network, adoption, hours):
    output.mkdir()
    graph_stats = write_graph(output, sites, layout)
    theoretical = {}
    summaries, assigned_rows, pool_rows = [], [], []
    baselines = {
        "minimum_delay": layout.nearest_assignments,
        "count_balanced": balance_rrh_counts(layout.pool_ids, layout.options_by_rrh),
    }
    for scenario in SCENARIOS:
        for hour in hours:
            demand = demands[scenario, hour]
            balanced = balance_traffic_load(layout.pool_ids, layout.options_by_rrh, demand).assignments
            if scenario == EXISTING_MIX:
                theoretical[hour] = balanced
            for method, assignments in {**baselines, "traffic_balanced": balanced}.items():
                if assignments.keys() != layout.options_by_rrh.keys() or any(
                    link not in layout.options_by_rrh[rrh_id] for rrh_id, link in assignments.items()
                ):
                    raise ValueError(f"Invalid {method} assignments in {name}.")
                key = (scenario, hour_label(hour), method)
                counts, loads, summary = evaluate_snapshot(layout, assignments, demand)
                summaries.append({
                    **dict(zip(SUMMARY_KEY, (name, len(sites), *key))), **summary,
                    "served_rrhs": len(assignments), "unserved_rrhs": len(layout.options_by_rrh) - len(assignments),
                    **graph_stats,
                })
                assigned_rows.extend((*key, *row) for row in assignment_rows(layout, assignments, demand))
                pool_rows.extend((*key, pool, counts[pool], loads[pool]) for pool in layout.pool_ids)

    adopted = theoretical[adoption]
    daily_methods = {**baselines, "traffic_balanced": adopted}
    daily_stats = write_daily_loads(output, layout, daily_methods, demands, network)
    write_hourly_changes(output, theoretical, adoption)
    write_csv(output / "rrh_assignments.csv", ("traffic_scenario", "hour", "method", *ASSIGNMENT_FIELDS), assigned_rows)
    write_csv(
        output / "pool_snapshot_loads.csv", ("traffic_scenario", "hour", "method", "pool_id", "rrh_count", "load_mbph"),
        pool_rows,
    )
    write_csv(
        output / "adopted_assignments.csv", ("adoption_hour", *ASSIGNMENT_FIELDS),
        ((hour_label(adoption), *row) for row in assignment_rows(layout, adopted, demands[EXISTING_MIX, adoption])),
    )
    for row in summaries:
        row.update(daily_stats[row["method"]] if row["traffic_scenario"] == EXISTING_MIX and row["hour"] == hour_label(adoption)
                   else dict.fromkeys(daily_stats[row["method"]], ""))
    write_csv(output / "scenario_summary.csv", tuple(summaries[0]), (row.values() for row in summaries))
    return summaries


def export_pool_scenarios(baseline: Path, config: Path, output_dir: Path, few_site_file=None):
    rrhs = read_traffic_rrhs(baseline / RRHS_FILE)
    candidate_count = len(candidate_indices(rrhs))
    if (len(rrhs), candidate_count) != (1220, 819):
        raise ValueError(f"Expected 1,220 RRHs and 819 distinct candidates; found {len(rrhs)} and {candidate_count}.")
    model = load_traffic_model(config)
    demands, network, peak, adoption, hours = prepare_demand(model, rrhs, homogeneous_all_hours=True)
    experiments = experiment_layouts(baseline, rrhs, few_site_file)
    manifest = {
        "inputs": {
            "baseline_directory": baseline.name,
            "baseline_sha256": {
                file: sha256((baseline / file).read_bytes()).hexdigest()
                for file in (RRHS_FILE, POOLS_FILE, ASSIGNMENTS_FILE, FEASIBLE_LINKS_FILE)
            },
            "traffic_config_sha256": sha256(config.read_bytes()).hexdigest(),
            "planning_config_sha256": sha256(CONFIG_FILE.read_bytes()).hexdigest(),
            "traffic_config": yaml.safe_load(config.read_text(encoding="utf-8")),
        },
        "rrh_count": len(rrhs), "distinct_candidate_sites": candidate_count, "configured_rrh_seed": DEFAULT_SEED,
        "constraints": {
            "max_distance_km_inclusive": MAX_LINK_DISTANCE_KM, "max_rtt_us_exclusive": MAX_ROUND_TRIP_DELAY_US,
            "propagation_speed_m_per_s": PROPAGATION_SPEED_M_PER_S, "pool_capacity_limit": None,
        },
        "unit": UNIT,
        "required_hours": list(map(hour_label, COMPARISON_HOURS)), "analysis_hours": list(map(hour_label, hours)),
        "traffic_scenarios": list(SCENARIOS), "designated_reference_hour": hour_label(model.designated_hour),
        "traffic_model_reference_hour": hour_label(model.reference_hour(peak)),
        "modeled_peak": {"hour": hour_label(peak), "network_load_mbph": network[peak], "tie_break": "earliest"},
        "adoption": {"hour": hour_label(adoption), "policy": model.adoption_policy, "traffic_scenario": EXISTING_MIX},
        "comparison_scope": "FEW changes placement as well as K. Pool IDs are scoped to each layout.",
        "layouts": {},
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as directory:
        staging = Path(directory)
        cross = []
        for name, sites, layout, placement, solver in experiments:
            k = len(sites)
            subdir = f"{name}_k{k}"
            manifest["layouts"][name] = {
                "directory": subdir, "k": k, "placement": placement,
                "selected_sites": [{"pool_id": site.pool_id, "candidate_record_id": site.candidate_record_id} for site in sites],
                "solver": solver,
            }
            cross.extend(run_layout(staging / subdir, name, sites, layout, demands, network, adoption, hours))
        write_csv(staging / "cross_scenario_comparison.csv", tuple(cross[0]), (row.values() for row in cross))
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for path in sorted(staging.iterdir()):
            if path.is_dir():
                target = output_dir / path.name
                target.mkdir(exist_ok=True)
                for file in sorted(path.iterdir()):
                    file.replace(target / file.name)
            else:
                path.replace(output_dir / path.name)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=TRAFFIC_CONFIG)
    placement = parser.add_mutually_exclusive_group()
    placement.add_argument("--few-sites", type=Path, default=PUBLISHED_FEW_SITES,
                           help="Reuse 20 candidate IDs in pool order (default: published layout).")
    placement.add_argument("--solve-few", action="store_true", help="Solve for a new minimum 20-site cover.")
    args = parser.parse_args()
    try:
        manifest = export_pool_scenarios(BASELINE, args.config, OUTPUT_DIR, None if args.solve_few else args.few_sites)
    except (OSError, ValueError, OverflowError, csv.Error, yaml.YAMLError) as error:
        parser.exit(1, f"Pool scenario experiment failed. {error}\n")
    for name, result in manifest["layouts"].items():
        print(f"{name.upper()} K={result['k']}: all {manifest['rrh_count']} RRHs assigned.")
    print(f"Pool scenario outputs: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
