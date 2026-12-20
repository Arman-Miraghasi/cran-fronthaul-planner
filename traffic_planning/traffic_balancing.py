"""Run the fixed K=35 traffic experiment with python -m traffic_planning.traffic_balancing."""

import argparse
import csv
import json
from hashlib import sha256
from itertools import combinations
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from select_bbu_pools import FEASIBLE_LINKS_FILE
from settings import (
    ASSIGNMENTS_FILE, MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US,
    POOLS_FILE, PROJECT_DIR, PROPAGATION_SPEED_M_PER_S, RRHS_FILE,
)

from . import TRAFFIC_CONFIG
from .assignment import balance_rrh_counts, balance_traffic_load
from .count_balancing import BASELINE
from .layouts import load_k35_layout
from .metrics import changed_rrh_ids, pool_counts, pool_traffic_loads, summarize_counts, summarize_traffic
from .reporting import plot_traffic_comparison, write_csv
from .traffic import COMPARISON_HOURS, HOURS, SCENARIOS, UNIT, find_peak_hour, hour_label, load_traffic_model, read_traffic_rrhs

OUTPUT_DIR = PROJECT_DIR / "results" / "traffic_planning" / "traffic_balancing_k35"
EXISTING_MIX = "existing_mix"
METHOD_LABELS = {
    "minimum_delay": "Minimum delay",
    "count_balanced": "RRH-count balancing",
    "traffic_balanced": "Traffic-load balancing",
}
ASSIGNMENT_FIELDS = (
    "record_id", "pool_id", "rrh_demand_mbph", "distance_km", "round_trip_delay_us",
    "feasible_pool_count", "is_forced", "baseline_pool_id",
)


def assignment_rows(layout, assignments, demand):
    for rrh_id, link in sorted(assignments.items()):
        option_count = len(layout.options_by_rrh[rrh_id])
        yield (
            rrh_id, link.pool_id, demand[rrh_id], link.distance_km, link.round_trip_delay_us,
            option_count, option_count == 1, layout.nearest_assignments[rrh_id].pool_id,
        )


def write_hourly_changes(output, assignments_by_hour, adopted_hour):
    summaries = []
    details = []
    for first, second in combinations(assignments_by_hour, 2):
        before, after = assignments_by_hour[first], assignments_by_hour[second]
        changed = changed_rrh_ids(before, after)
        labels = (hour_label(first), hour_label(second))
        summaries.append((
            *labels, adopted_hour in (first, second), len(changed),
            100 * len(changed) / len(before), len(before) - len(changed),
        ))
        details.extend(
            (*labels, rrh_id, before[rrh_id].pool_id, after[rrh_id].pool_id, rrh_id in changed)
            for rrh_id in sorted(before)
        )
    write_csv(
        output / "hourly_reassignment_counts.csv",
        ("from_hour", "to_hour", "includes_adopted_hour", "changed_rrhs", "changed_percent", "unchanged_rrhs"),
        summaries,
    )
    write_csv(
        output / "hourly_reassignment_details.csv",
        ("from_hour", "to_hour", "record_id", "from_pool_id", "to_pool_id", "changed_pool"),
        details,
    )


def write_method_comparisons(output, layout, snapshots, demands, adopted_hour, analysis_hours):
    static_methods = {
        "minimum_delay": layout.nearest_assignments,
        "count_balanced": balance_rrh_counts(layout.pool_ids, layout.options_by_rrh),
    }
    pool_rows = []
    summaries = {}
    adopted_loads = {}
    for (scenario, hour), result in snapshots.items():
        demand = demands[scenario, hour]
        for method, assignments in {**static_methods, "traffic_balanced": result.assignments}.items():
            counts, loads, summary = evaluate_snapshot(layout, assignments, demand)
            key = (scenario, hour_label(hour), method)
            summaries[key] = summary
            pool_rows.extend((*key, pool, loads[pool], counts[pool]) for pool in layout.pool_ids)
            if (scenario, hour) == (EXISTING_MIX, adopted_hour):
                adopted_loads[method] = tuple(loads.values())

    write_csv(
        output / "pool_traffic_comparison.csv",
        ("scenario", "hour", "method", "pool_id", "load_mbph", "rrh_count"), pool_rows,
    )
    write_csv(
        output / "traffic_balancing_summary.csv",
        ("scenario", "hour", "method", *next(iter(summaries.values()))),
        ((*key, *summary.values()) for key, summary in summaries.items()),
    )
    plot_traffic_comparison(
        output / "pool_traffic_comparison.png", layout.pool_ids,
        ((label, adopted_loads[method]) for method, label in METHOD_LABELS.items()),
        f"Pool traffic at {hour_label(adopted_hour)} with the existing profile mix",
        "BBU pool", f"Traffic load ({UNIT})", by_pool=True,
    )
    labels = [hour_label(hour) for hour in analysis_hours]
    plot_traffic_comparison(
        output / "traffic_fairness_comparison.png", labels,
        (
            (label, [summaries[EXISTING_MIX, hour, method]["traffic_jain_fairness_index"] for hour in labels])
            for method, label in METHOD_LABELS.items()
        ),
        "Traffic fairness by analysis hour with the existing profile mix",
        "Hour of day", "Jain's traffic fairness index",
    )


def fixed_load_rows(layout, adopted, demands, network):
    counts = pool_counts(layout.pool_ids, adopted)
    for hour in HOURS:
        loads = pool_traffic_loads(layout.pool_ids, adopted, demands[EXISTING_MIX, hour])
        summarize_traffic(loads, network[hour])  # Verify conservation on the unchanged mapping.
        for pool in layout.pool_ids:
            yield hour_label(hour), pool, loads[pool], counts[pool]


def evaluate_snapshot(layout, assignments, demand):
    loads = pool_traffic_loads(layout.pool_ids, assignments, demand)
    counts = pool_counts(layout.pool_ids, assignments)
    summary = summarize_counts(layout, assignments, counts)
    summary["rrh_count_jain_fairness_index"] = summary.pop("jain_fairness_index")
    summary.update(summarize_traffic(loads, fsum(demand.values())))
    return counts, loads, summary


def prepare_demand(model, rrhs, *, homogeneous_all_hours=False):
    demands = {
        (EXISTING_MIX, hour): {rrh.record_id: model.rrh_demand(rrh, hour) for rrh in rrhs}
        for hour in HOURS
    }
    network = tuple(fsum(demands[EXISTING_MIX, hour].values()) for hour in HOURS)
    peak = find_peak_hour(network)
    adoption = model.adoption_hour(peak)
    analysis_hours = sorted({*COMPARISON_HOURS, peak, adoption})
    scenarios = [scenario for scenario in SCENARIOS if scenario != EXISTING_MIX]
    if homogeneous_all_hours:
        analysis_hours = sorted({*analysis_hours, model.designated_hour})
    homogeneous_hours = analysis_hours if homogeneous_all_hours else [adoption]
    for scenario in scenarios:
        for hour in homogeneous_hours:
            demands[scenario, hour] = {
                rrh.record_id: model.rrh_demand(rrh, hour, scenario) for rrh in rrhs
            }
    return demands, network, peak, adoption, analysis_hours


def export_traffic_balancing(baseline_dir: Path, config_path: Path, output_dir: Path):
    layout = load_k35_layout(baseline_dir)
    model = load_traffic_model(config_path)
    rrhs = read_traffic_rrhs(baseline_dir / RRHS_FILE)
    demands, network, peak, adoption, analysis_hours = prepare_demand(model, rrhs)
    scenarios = [scenario for scenario in SCENARIOS if scenario != EXISTING_MIX]
    snapshots = {
        key: balance_traffic_load(layout.pool_ids, layout.options_by_rrh, demands[key])
        for key in [(EXISTING_MIX, hour) for hour in analysis_hours] + [(scenario, adoption) for scenario in scenarios]
    }
    adopted = snapshots[EXISTING_MIX, adoption].assignments
    forced_counts = pool_counts(layout.pool_ids, {
        rrh_id: options[0] for rrh_id, options in layout.options_by_rrh.items() if len(options) == 1
    })
    metadata = {
        "unit": UNIT,
        "unit_definition": "Megabytes per hour",
        "curve_source": model.curve_source,
        "configuration": {"filename": config_path.name, "sha256": sha256(config_path.read_bytes()).hexdigest()},
        "phase2_input_directory": baseline_dir.name,
        "phase2_input_sha256": {
            name: sha256((baseline_dir / name).read_bytes()).hexdigest()
            for name in (RRHS_FILE, POOLS_FILE, ASSIGNMENTS_FILE, FEASIBLE_LINKS_FILE)
        },
        "rrh_count": len(rrhs),
        "active_pool_ids": layout.pool_ids,
        "feasible_link_count": sum(map(len, layout.options_by_rrh.values())),
        "link_limits": {
            "distance_km_inclusive": MAX_LINK_DISTANCE_KM,
            "rtt_us_exclusive": MAX_ROUND_TRIP_DELAY_US,
            "propagation_speed_m_per_s": PROPAGATION_SPEED_M_PER_S,
        },
        "required_hours": [hour_label(hour) for hour in COMPARISON_HOURS],
        "analysis_hours": [hour_label(hour) for hour in analysis_hours],
        "designated_reference_hour": hour_label(model.designated_hour),
        "traffic_model_reference_hour": hour_label(model.reference_hour(peak)),
        "modeled_peak": {"hour": hour_label(peak), "network_demand_mbph": network[peak], "tie_break": "earliest_hour"},
        "adoption": {
            "hour": hour_label(adoption), "policy": model.adoption_policy, "scenario": EXISTING_MIX,
            "reason": (
                "Explicit Stage 4 adoption policy uses the designated reference hour."
                if model.adoption_policy == "designated_reference"
                else "Maximum total hourly demand of the existing RRH profile mix."
            ),
        },
        "algorithm": {
            "type": "deterministic_greedy",
            "global_optimality_guaranteed": False,
            "mandatory_assignments_first": True,
            "flexible_rrh_order": ["feasible_option_count", "descending_demand_mbph", "record_id"],
            "pool_selection_order": ["projected_pool_load_mbph", "distance_km", "pool_id"],
            "processing_capacity_limit": None,
        },
        "metric_definitions": {
            "p95_distance_km": "Nearest rank on selected link distances",
            "stddev_pool_load_mbph": "Population standard deviation including all active pools",
            "zero_load": {"traffic_jain_fairness_index": 1.0, "traffic_coefficient_of_variation": 0.0},
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as directory:
        output = Path(directory)
        write_csv(
            output / "hourly_traffic_assignments.csv", ("hour", *ASSIGNMENT_FIELDS),
            (
                (hour_label(hour), *row) for hour in analysis_hours
                for row in assignment_rows(layout, snapshots[EXISTING_MIX, hour].assignments, demands[EXISTING_MIX, hour])
            ),
        )
        write_csv(
            output / "adopted_traffic_assignments.csv", ("adoption_hour", *ASSIGNMENT_FIELDS),
            ((hour_label(adoption), *row) for row in assignment_rows(layout, adopted, demands[EXISTING_MIX, adoption])),
        )
        write_csv(
            output / "homogeneous_traffic_assignments.csv", ("scenario", "hour", *ASSIGNMENT_FIELDS),
            (
                (scenario, hour_label(adoption), *row) for scenario in scenarios
                for row in assignment_rows(layout, snapshots[scenario, adoption].assignments, demands[scenario, adoption])
            ),
        )
        write_csv(
            output / "mandatory_pool_loads.csv", ("scenario", "hour", "pool_id", "forced_rrhs", "initial_load_mbph"),
            (
                (scenario, hour_label(hour), pool, forced_counts[pool], load)
                for (scenario, hour), result in snapshots.items()
                for pool, load in result.mandatory_loads_mbph.items()
            ),
        )
        write_csv(
            output / "fixed_adopted_hourly_loads.csv", ("hour", "pool_id", "load_mbph", "rrh_count"),
            fixed_load_rows(layout, adopted, demands, network),
        )
        write_method_comparisons(output, layout, snapshots, demands, adoption, analysis_hours)
        write_hourly_changes(output, {hour: snapshots[EXISTING_MIX, hour].assignments for hour in analysis_hours}, adoption)
        (output / "traffic_balancing_metadata.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        for path in sorted(output.iterdir()):
            path.replace(output_dir / path.name)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=TRAFFIC_CONFIG)
    args = parser.parse_args()
    try:
        result = export_traffic_balancing(BASELINE, args.config, OUTPUT_DIR)
    except (OSError, ValueError, OverflowError, csv.Error, yaml.YAMLError) as error:
        parser.exit(1, f"Traffic load balancing failed. {error}\n")
    print(f"Modeled peak: {result['modeled_peak']['hour']}")
    print(f"Adopted physical assignment: {result['adoption']['hour']}")
    print(f"Traffic balancing outputs: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
