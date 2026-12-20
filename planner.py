"""Reproduce and verify the Barcelona C-RAN planning study from its saved station snapshot."""

import argparse
import json
from pathlib import Path

import plot_bbu_results
import process_stations
import select_bbu_pools
from phase3 import PUBLISHED_FEW_SITES, TRAFFIC_CONFIG, multiplexing
from phase3.count_balancing import export_count_balancing
from phase3.final_report import generate_report
from phase3.multiplexing_verification import verify_multiplexing
from phase3.pool_scenarios import export_pool_scenarios
from phase3.reporting import export_traffic_model
from phase3.traffic import load_traffic_model
from phase3.traffic_balancing import export_traffic_balancing
from phase3.verification import verify
from phase3.verification_figures import verify_figures
from settings import PROJECT_DIR, RAW_STATIONS_FILE, RRHS_FILE
from task4.verify import verify_link_budget
from verify_min_delay import audit as audit_min_delay


def export_load_study(results, baseline, traffic_config=TRAFFIC_CONFIG):
    phase3 = results / "phase3"
    export_traffic_model(load_traffic_model(traffic_config), baseline / RRHS_FILE, phase3 / "traffic_model")
    export_count_balancing(baseline, phase3 / "count_balancing_k35")
    export_traffic_balancing(baseline, traffic_config, phase3 / "traffic_balancing_k35")
    export_pool_scenarios(baseline, traffic_config, phase3 / "pool_scenarios", PUBLISHED_FEW_SITES)
    return generate_report(results, phase3 / "final_report")


def run(output, traffic_config=TRAFFIC_CONFIG):
    results = output / "results"
    verification = results / "phase3" / "verification"
    summary_path = verification / "verification_summary.json"
    summary_path.unlink(missing_ok=True)
    processed = output / "dataset" / "stations_for_simulation.csv"
    print("Processing the saved Barcelona station snapshot.", flush=True)
    process_stations.main([str(RAW_STATIONS_FILE), "--output", str(processed)])

    baseline = results / "min_delay_from_30"
    minimum_delay = {}
    for start in (30, 40):
        directory = results / f"min_delay_from_{start}"
        select_bbu_pools.main([str(processed), "--candidate-pools", str(start), "--results-dir", str(directory)])
        plot_bbu_results.main(["--results-dir", str(directory)])
        audit = audit_min_delay(directory, verification / f"phase2_from_{start}.json", processed_file=processed)
        minimum_delay[str(start)] = {
            "checks_passed": audit["checks_passed"], "selected_k": audit["minimum_feasible_k"],
        }
        print(f"Verified the minimum-delay run starting from K={start}.", flush=True)

    print("Generating the load study and report.", flush=True)
    export_load_study(results, baseline, traffic_config)
    network, pool_gains = multiplexing.run(results / "task6", baseline=baseline, config=traffic_config)
    multiplexing.plot(results / "task6", network, pool_gains)
    numerical = verify(results, processed=processed, traffic=traffic_config)
    figures = verify_figures(results)
    task4 = verify_link_budget(baseline, processed=processed)
    task6 = verify_multiplexing(results)

    summary = {
        "phase2": minimum_delay,
        "rrhs": numerical["rrh_count"],
        "candidate_sites": numerical["candidate_site_count"],
        "minimum_candidate_cover": numerical["independent_cover_certificate"]["certified_integer_lower_bound"],
        "assignment_rows_checked": numerical["stage5_assignment_rows_checked"],
        "modeled_peak_hour": numerical["modeled_peak_hour"],
        "peak_network_load_mbph": numerical["peak_network_load_mbph"],
        "report_figures_checked": figures["figure_count"],
        "report_tables_checked": figures["csv_table_count"],
        "task4": task4,
        "task6": {
            **task6,
            "multiplexing_gain_by_k": {row["k"]: row["gain"] for row in network if row["method"] == "MG"},
            "gap_mbph_by_k": {row["k"]: row["gap_mbph"] for row in network if row["method"] == "MG"},
        },
    }
    summary_path.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Verification summary written to {summary_path}.")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_DIR / "runs" / "barcelona")
    parser.add_argument("--traffic-config", type=Path, default=TRAFFIC_CONFIG)
    args = parser.parse_args()
    run(args.output_dir.resolve(), args.traffic_config.resolve())


if __name__ == "__main__":
    main()
