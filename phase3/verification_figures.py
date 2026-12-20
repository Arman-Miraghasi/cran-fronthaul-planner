"""Check the plot artists and reproduce the saved report in an isolated directory."""

import json
from collections import defaultdict
from hashlib import sha256
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from . import final_report
from .verification import METHODS, RESULTS, close, indexed, read_json, require, rows

SCENARIO_ORDER = ("all_residential", "all_office", "existing_mix")
METHOD_LABELS = ("Minimum delay", "RRH-count balancing", "Traffic-load balancing")
SCENARIO_LABELS = ("All residential", "All office", "Existing profile mix")


def expected_artists(results):
    phase3 = results / "phase3"
    experiment = phase3 / "pool_scenarios"
    manifest = read_json(experiment / "manifest.json")
    peak, adopted = (manifest[key]["hour"] for key in ("modeled_peak", "adoption"))
    reference = manifest["designated_reference_hour"]
    expected = {}
    for name, item in manifest["layouts"].items():
        directory = experiment / item["directory"]
        k = item["k"]
        pools = [row["pool_id"] for row in rows(directory / "active_pools.csv")]
        snapshots = indexed(rows(directory / "pool_snapshot_loads.csv"), "traffic_scenario", "hour", "method", "pool_id")
        fixed = indexed(rows(directory / "fixed_hourly_pool_loads.csv"), "method", "hour", "pool_id")
        for path, label, series in (
            ("rrh_counts", "Assigned RRHs", [[snapshots["existing_mix", adopted, m, p]["rrh_count"] for p in pools] for m in METHODS]),
            ("peak_pool_load", "Traffic load (MBph)", [[fixed[m, peak, p]["load_mbph"] for p in pools] for m in METHODS]),
            ("mean_daily_pool_load", "Mean hourly traffic (MBph)",
             [[fsum(float(row["load_mbph"]) for (method, _, pool), row in fixed.items() if (method, pool) == (m, p)) / 24
               for p in pools] for m in METHODS]),
        ):
            expected[f"balancing/{path}_k{k}.png"] = [(pools, "BBU pool ID", label, METHOD_LABELS, series)]
        expected[f"traffic_scenarios/balanced_sensitivity_k{k}.png"] = [(
            pools, "BBU pool ID", "Traffic load (MBph)", SCENARIO_LABELS,
            [[snapshots[s, reference, "traffic_balanced", p]["load_mbph"] for p in pools] for s in SCENARIO_ORDER],
        )]
        bins = ["[0, 1)", "[1, 2)", "[2, 3)", "[3, 4)", "[4, 5]"]
        histogram = defaultdict(lambda: [0] * 5)
        for row in rows(directory / "rrh_assignments.csv"):
            if row["traffic_scenario"] == "existing_mix" and row["hour"] == adopted:
                histogram[row["method"]][int(float(row["distance_km"]))] += 1
        order = (0, 2, 1)
        expected[f"distance_analysis/assigned_distance_k{k}.png"] = [(
            bins, "Assigned-link distance interval (km)", "Assigned RRHs", tuple(METHOD_LABELS[i] for i in order),
            [histogram[METHODS[i]] for i in order],
        )]
        if name == "normal":
            for hour in ("08:00", "15:00", "21:00"):
                expected[f"baseline/minimum_delay_{hour[:2]}00.png"] = [(
                    pools, "BBU pool ID", "Traffic load (MBph)", ("Minimum delay",),
                    [[snapshots["existing_mix", hour, "minimum_delay", p]["load_mbph"] for p in pools]],
                )]
            for hour in {reference, peak}:
                expected[f"baseline/scenario_loads_{hour[:2]}00.png"] = [(
                    pools, "BBU pool ID", "Traffic load (MBph)", SCENARIO_LABELS,
                    [[snapshots[s, hour, "minimum_delay", p]["load_mbph"] for p in pools] for s in SCENARIO_ORDER],
                )]
    cross = indexed(rows(phase3 / "final_report/tables/cross_layout_comparison.csv"), "layout", "method")
    layout_order = ("few", "normal", "many")
    labels = [f"{name.title()}\nK={manifest['layouts'][name]['k']}" for name in layout_order]
    for chart, fields in (
        ("fairness_and_load", (("traffic_jain_fairness_index", "Traffic Jain index"),
                               ("rrh_count_jain_fairness_index", "RRH-count Jain index"),
                               ("peak_max_pool_load_mbph", "Maximum load (MBph)"))),
        ("link_tradeoffs", (("mean_distance_km", "Mean distance (km)"), ("mean_rtt_us", "Mean RTT (microseconds)"),
                           ("reassigned_rrhs", "RRHs reassigned"))),
        ("coverage_and_alternatives", (("forced_rrhs", "Single-option RRHs"), ("alternative_percent", "RRHs with alternatives (%)"),
                                      ("coverage_percent", "Modeled coverage (%)"))),
    ):
        expected[f"pool_comparison/{chart}.png"] = [
            (labels, "", unit, METHOD_LABELS, [[cross[name, m][field] for name in layout_order] for m in METHODS])
            for field, unit in fields
        ]
    daily = rows(phase3 / "traffic_model/hourly_network_loads.csv")
    profiles = rows(phase3 / "traffic_model/hourly_profiles.csv")
    expected_lines = {
        "baseline/network_daily_traffic.png": (
            "Total traffic (MBph)", [row["total_network_load_mbph"] for row in daily], peak, reference,
        ),
        "baseline/rrh_traffic_profiles.png": (
            "Traffic per RRH (MBph)", [[row[f"{profile}_mbph_per_rrh"] for row in profiles]
                                      for profile in ("residential", "office", "mixed")],
        ),
    }
    return expected, expected_lines


def check_series(actual, expected, name):
    require(len(actual) == len(expected) and all(close(value, target) for value, target in zip(actual, expected)),
            f"Plotted values mismatch: {name}.")


def bundle_hashes(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def verify_figures(results=RESULTS):
    expected, lines = expected_artists(results)
    published = results / "phase3" / "final_report"
    method_colors = {}
    shared_scales = defaultdict(set)
    original_figure = final_report.Artifacts.figure
    checked = []

    def observe(artifacts, fig, name, requirements, caption):
        if name in expected:
            require(len(fig.axes) == len(expected[name]), f"Incorrect axes count for {name}.")
            for ax, (categories, x_label, y_label, names, series) in zip(fig.axes, expected[name]):
                require(ax.get_xlabel() == x_label and ax.get_ylabel() == y_label and
                        [label.get_text() for label in ax.get_xticklabels()] == categories, f"Axis labels differ in {name}.")
                require(tuple(container.get_label() for container in ax.containers) == names, f"Wrong legend names in {name}.")
                for container, values in zip(ax.containers, series):
                    check_series([bar.get_height() for bar in container], values, name)
                    label = container.get_label()
                    if label in METHOD_LABELS:
                        color = container[0].get_facecolor()
                        require(method_colors.setdefault(label, color) == color, f"Inconsistent method color in {name}.")
                family, _, _ = name.partition("_k")
                if "_k" in name:
                    shared_scales[family].add(tuple(ax.get_ylim()))
        else:
            ax = fig.axes[0]
            y_label, values, *hours = lines[name]
            require(ax.get_xlabel() == "Hour of day" and ax.get_ylabel() == y_label, f"Line chart axes differ in {name}.")
            if hours:
                peak, reference = hours
                markers = [(peak, "Modeled peak"), (reference, "Reference")] if peak != reference else [
                    (peak, "Reference and modeled peak"),
                ]
                require(len(ax.lines) == len(markers) + 1, "Daily demand chart has unexpected reference markers.")
                check_series(ax.lines[0].get_ydata(), values, name)
                for line, (hour, prefix) in zip(ax.lines[1:], markers):
                    require(line.get_label() == f"{prefix} {hour}", "Incorrect hour marker legend.")
                    check_series(line.get_xdata(), [int(hour[:2])] * 2, name)
            else:
                require(tuple(line.get_label() for line in ax.lines) == ("Residential", "Office", "Mixed"), "Incorrect profile legend.")
                for line, curve in zip(ax.lines, values):
                    check_series(line.get_ydata(), curve, name)
        checked.append(name)
        original_figure(artifacts, fig, name, requirements, caption)

    with TemporaryDirectory(prefix="cran-figure-reproduction-") as directory:
        output = Path(directory)
        with patch.object(final_report.Artifacts, "figure", observe):
            generated = final_report.generate_report(results, output)
        require(set(checked) == expected.keys() | lines.keys() and len(checked) == len(set(checked)), "Figure inventory mismatch.")
        require(all(len(limits) == 1 for limits in shared_scales.values()), "Equivalent charts use different vertical scales.")
        require(bundle_hashes(output) == bundle_hashes(published), "Saved report differs from the clean reproduction.")
        assets = []
        for name in sorted(checked):
            with Image.open(published / name) as image:
                image.load()
                require(all(close(value, 299.9994) for value in image.info["dpi"]), f"Figure is not 300 DPI: {name}.")
                assets.append({"path": name, "width_px": image.width, "height_px": image.height})
    result = {"figure_count": len(checked), "csv_table_count": sum(item["path"].endswith(".csv") for item in generated["artifacts"]),
              "figure_artists_match_sources": True, "clean_reproduction_matches_saved_bundle": True, "figures": assets}
    output = results / "phase3" / "verification"
    output.mkdir(parents=True, exist_ok=True)
    (output / "figure_verification.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Checked plotted values and reproduced {len(checked)} PNGs byte for byte.")


    return result


if __name__ == "__main__":
    verify_figures()
