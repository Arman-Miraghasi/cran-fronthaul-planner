"""Reproduce the Barcelona C-RAN planning study from its saved station snapshot."""

import argparse
from pathlib import Path

import plot_bbu_results
import process_stations
import select_bbu_pools
from traffic_planning import PUBLISHED_FEW_SITES, TRAFFIC_CONFIG, multiplexing
from traffic_planning.count_balancing import export_count_balancing
from traffic_planning.load_report import generate_report
from traffic_planning.pool_scenarios import export_pool_scenarios
from traffic_planning.reporting import export_traffic_model
from traffic_planning.traffic import load_traffic_model
from traffic_planning.traffic_balancing import export_traffic_balancing
from settings import PROJECT_DIR, RAW_STATIONS_FILE, RRHS_FILE


def export_load_study(results, baseline, traffic_config=TRAFFIC_CONFIG):
    traffic_results = results / "traffic_planning"
    export_traffic_model(load_traffic_model(traffic_config), baseline / RRHS_FILE, traffic_results / "traffic_model")
    export_count_balancing(baseline, traffic_results / "count_balancing_k35")
    export_traffic_balancing(baseline, traffic_config, traffic_results / "traffic_balancing_k35")
    export_pool_scenarios(baseline, traffic_config, traffic_results / "pool_scenarios", PUBLISHED_FEW_SITES)
    return generate_report(results, traffic_results / "load_report")


def run(output, traffic_config=TRAFFIC_CONFIG):
    results = output / "results"
    processed = output / "dataset" / "stations_for_simulation.csv"
    print("Processing the saved Barcelona station snapshot.", flush=True)
    process_stations.main([str(RAW_STATIONS_FILE), "--output", str(processed)])

    baseline = results / "min_delay_from_30"
    for start in (30, 40):
        directory = results / f"min_delay_from_{start}"
        select_bbu_pools.main([str(processed), "--candidate-pools", str(start), "--results-dir", str(directory)])
        plot_bbu_results.main(["--results-dir", str(directory)])

    print("Generating the load study and report.", flush=True)
    export_load_study(results, baseline, traffic_config)
    multiplexing_results = results / "multiplexing"
    network, pool_gains = multiplexing.run(multiplexing_results, baseline=baseline, config=traffic_config)
    multiplexing.plot(multiplexing_results, network, pool_gains)
    print(f"Results written to {results}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "runs" / "barcelona")
    parser.add_argument("--traffic-config", type=Path, default=TRAFFIC_CONFIG)
    args = parser.parse_args()
    run(args.output_dir.resolve(), args.traffic_config.resolve())


if __name__ == "__main__":
    main()
