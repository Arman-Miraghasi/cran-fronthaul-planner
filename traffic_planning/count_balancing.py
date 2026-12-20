"""Run the RRH-count comparison with python -m traffic_planning.count_balancing."""

import argparse
import csv
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from matplotlib.ticker import MaxNLocator

from plot_bbu_results import plt, save_figure, style_axes
from select_bbu_pools import FEASIBLE_LINKS_FILE
from settings import (
    ASSIGNMENTS_FILE,
    MAX_LINK_DISTANCE_KM,
    MAX_ROUND_TRIP_DELAY_US,
    POOLS_FILE,
    PROJECT_DIR,
    PROPAGATION_SPEED_M_PER_S,
    RRHS_FILE,
)

from .assignment import balance_rrh_counts
from .layouts import load_k35_layout
from .metrics import pool_counts, summarize_counts
from .reporting import write_csv

BASELINE = PROJECT_DIR / "results" / "min_delay_from_30"
OUTPUT_DIR = PROJECT_DIR / "results" / "traffic_planning" / "count_balancing_k35"


def plot_pool_counts(path, minimum_delay, balanced):
    fig, ax = plt.subplots(figsize=(13.5, 5), layout="constrained")
    positions = range(len(minimum_delay))
    ax.bar([x - 0.2 for x in positions], minimum_delay.values(), width=0.4,
           color="#166a98", label="Minimum delay")
    ax.bar([x + 0.2 for x in positions], balanced.values(), width=0.4,
           color="#a75013", label="RRH-count balancing")
    ax.set_xticks(positions, tuple(minimum_delay), rotation=55, ha="right", fontsize=8)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set(xlabel="BBU pool", ylabel="Assigned RRHs", ylim=(0, None))
    ax.set_title("RRH counts per pool before and after balancing", loc="left")
    ax.legend(frameon=False)
    style_axes(ax)
    ax.xaxis.grid(False)
    save_figure(fig, path)


def assignment_rows(layout, balanced):
    for rrh_id, link in sorted(balanced.items()):
        baseline = layout.nearest_assignments[rrh_id]
        option_count = len(layout.options_by_rrh[rrh_id])
        yield (
            rrh_id, link.pool_id, link.distance_km, link.round_trip_delay_us,
            option_count, option_count == 1, baseline.pool_id, baseline.distance_km,
            baseline.round_trip_delay_us, link.pool_id != baseline.pool_id,
        )


def export_count_balancing(baseline_dir: Path, output_dir: Path):
    layout = load_k35_layout(baseline_dir)

    balanced = balance_rrh_counts(layout.pool_ids, layout.options_by_rrh)
    baseline_counts = pool_counts(layout.pool_ids, layout.nearest_assignments)
    balanced_counts = pool_counts(layout.pool_ids, balanced)
    forced_counts = pool_counts(layout.pool_ids, {
        rrh_id: options[0] for rrh_id, options in layout.options_by_rrh.items() if len(options) == 1
    })
    comparison = {
        "minimum_delay": summarize_counts(layout, layout.nearest_assignments, baseline_counts),
        "count_balanced": summarize_counts(layout, balanced, balanced_counts),
    }
    most_forced = max(layout.pool_ids, key=forced_counts.__getitem__)
    metadata = {
        "input_directory": baseline_dir.name,
        "input_sha256": {
            name: sha256((baseline_dir / name).read_bytes()).hexdigest()
            for name in (RRHS_FILE, POOLS_FILE, ASSIGNMENTS_FILE, FEASIBLE_LINKS_FILE)
        },
        "stage": "final",
        "active_pool_ids": list(layout.pool_ids),
        "feasible_links": sum(map(len, layout.options_by_rrh.values())),
        "link_limits": {
            "max_distance_km_inclusive": MAX_LINK_DISTANCE_KM,
            "max_rtt_us_exclusive": MAX_ROUND_TRIP_DELAY_US,
            "propagation_speed_m_per_s": PROPAGATION_SPEED_M_PER_S,
        },
        "algorithm": {
            "rrh_order": ["feasible_pool_count", "record_id"],
            "pool_selection_order": ["current_rrh_count", "distance_km", "pool_id"],
            "processing_capacity_limit": None,
        },
        "metric_definitions": {
            "stddev_rrhs_per_pool": "Population standard deviation across all active pools",
            "coefficient_of_variation": "Population standard deviation divided by the mean",
            "p95_distance_km": "Nearest-rank percentile on assigned-link distances",
        },
        "most_forced_pool": {
            "pool_id": most_forced,
            "forced_rrhs": forced_counts[most_forced],
            "minimum_delay_rrhs": baseline_counts[most_forced],
            "count_balanced_rrhs": balanced_counts[most_forced],
        },
        "comparison": comparison,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as directory:
        staging = Path(directory)
        write_csv(
            staging / "count_balanced_assignments.csv",
            (
                "record_id", "pool_id", "distance_km", "round_trip_delay_us", "feasible_pool_count",
                "is_forced", "baseline_pool_id", "baseline_distance_km", "baseline_rtt_us", "reassigned",
            ),
            assignment_rows(layout, balanced),
        )
        write_csv(
            staging / "pool_rrh_counts.csv",
            ("pool_id", "minimum_delay_rrhs", "count_balanced_rrhs", "forced_rrhs", "rrh_count_change"),
            (
                (pool, baseline_counts[pool], balanced_counts[pool], forced_counts[pool],
                 balanced_counts[pool] - baseline_counts[pool])
                for pool in layout.pool_ids
            ),
        )
        write_csv(
            staging / "count_balancing_comparison.csv",
            ("method", *comparison["minimum_delay"]),
            ((method, *metrics.values()) for method, metrics in comparison.items()),
        )
        plot_pool_counts(staging / "rrh_count_comparison.png", baseline_counts, balanced_counts)
        (staging / "count_balancing_metadata.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        for path in sorted(staging.iterdir()):
            path.replace(output_dir / path.name)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        metadata = export_count_balancing(BASELINE, OUTPUT_DIR)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"RRH count balancing failed. {error}\n")
    result = metadata["comparison"]["count_balanced"]
    print(f"Assigned {result['rrh_count']} RRHs, including {result['reassigned_rrhs']} reassigned.")
    print(f"Count balancing outputs: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
