"""Generate the traffic-balancing figures and tables with python -m traffic_planning.load_report."""

import argparse
import csv
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from matplotlib.ticker import MaxNLocator, StrMethodFormatter

from plot_bbu_results import plt, style_axes
from settings import PROJECT_DIR

from .load_report_data import (
    DISTANCE_BINS,
    HOUR_LABELS,
    LAYOUTS,
    METHODS,
    load_report_data,
)
from .reporting import SCENARIO_LABELS, write_csv
from .traffic import COMPARISON_HOURS, hour_label
from .traffic_balancing import EXISTING_MIX, METHOD_LABELS

RESULTS = PROJECT_DIR / "results"
OUTPUT = RESULTS / "traffic_planning" / "load_report"
DPI = 300
METHOD_COLORS = ("#17678D", "#A35113", "#167757")
SCENARIO_ORDER = ("all_residential", "all_office", EXISTING_MIX)
SCENARIO_COLORS = ("#4378A6", "#9564AA", "#53626F")
REQUIREMENTS = {
    "profiles": "Assignment p. 1 - 24-hour profiles for residential, office, and mixed RRHs",
    "baseline_hours": "Assignment p. 1, 1a - separate minimum-delay load figures at 08:00, 15:00, and 21:00",
    "baseline_sensitivity": "Assignment p. 1, 1b - grouped baseline profiles at the reference and modeled peak",
    "network": "Assignment p. 1, 1c - total daily network demand, following the written Figure 4.21 description",
    "assigned_counts": "Assignment p. 2, 2a(i-ii) - per-pool RRH counts by method",
    "hour_changes": "Assignment p. 2, 2b - theoretical hour-to-hour RRH changes and fixed adoption",
    "sensitivity": "Assignment p. 2, 2c - traffic balancing with residential, office, and mixed demand",
    "distances": "Assignment p. 2, 2d - assigned-link distance bins, following the written Figure 4.3 description",
    "daily_mean": "Assignment p. 2, 2e - per-pool 24-hour mean demand, following the written Figure 4.4 description",
    "cross_layout": "Assignment p. 2 and Stage 5B - three layouts, fairness, concentration, distance, RTT and coverage",
    "peak_load": "Stage 5B - per-pool traffic load by method at the modeled peak and adopted mapping",
    "provisioning": "Assignment p. 1 - processing-card provisioning requires an approved capacity model",
}


def label_layout(name):
    return f"{name.title()} pools (K={LAYOUTS[name]})"


def axes_bars(
    ax, categories, series, ylabel, *, pools=False, limit=None, integer=False
):
    step = range(len(categories))
    width = 0.76 / len(series)
    for index, (label, color, values) in enumerate(series):
        shift = (index - (len(series) - 1) / 2) * width
        ax.bar([x + shift for x in step], values, width=width, color=color, label=label)
    ax.set_xticks(step, categories)
    if pools:
        ax.tick_params(axis="x", labelrotation=55, labelsize=8)
        for label in ax.get_xticklabels():
            label.set_horizontalalignment("right")
        ax.set_xlabel("BBU pool ID")
    ax.set(ylabel=ylabel, ylim=(0, limit if limit != 0 else 1))
    if integer:
        ax.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=5))
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    style_axes(ax)
    ax.xaxis.grid(False)


class Artifacts:
    def __init__(self, root):
        self.root = root
        self.items = []

    def add(self, name, requirement, caption):
        self.items.append(
            {"path": name, "requirements": list(requirement), "caption": caption}
        )
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def figure(self, fig, name, requirements, caption):
        try:
            fig.savefig(
                self.add(name, requirements, caption), dpi=DPI, facecolor="white"
            )
        finally:
            plt.close(fig)

    def table(self, name, requirements, caption, fields, rows):
        write_csv(self.add(f"tables/{name}.csv", requirements, caption), fields, rows)


def bar_figure(
    artifacts,
    path,
    requirements,
    title,
    categories,
    series,
    ylabel,
    *,
    note,
    pools=False,
    limit=None,
    integer=False,
    xlabel=None,
):
    fig, ax = plt.subplots(
        figsize=(max(11, len(categories) * 0.29), 5.2) if pools else (8, 4.6),
        layout="constrained",
    )
    axes_bars(ax, categories, series, ylabel, pools=pools, limit=limit, integer=integer)
    fig.suptitle(title, fontsize=15, fontweight="bold")
    ax.set_title(note, fontsize=9, loc="left", color="#45535D", pad=8)
    if xlabel:
        ax.set_xlabel(xlabel)
    if len(series) > 1:
        ax.legend(loc="upper right", frameon=True, fontsize=9)
    artifacts.figure(fig, path, requirements, f"{title}. {note}.")


def method_series(data):
    return [
        (METHOD_LABELS[method], color, data[method])
        for method, color in zip(METHODS, METHOD_COLORS)
    ]


def scenario_series(data):
    return [
        (SCENARIO_LABELS[scenario], color, data[scenario])
        for scenario, color in zip(SCENARIO_ORDER, SCENARIO_COLORS)
    ]


def line_figure(
    artifacts, name, requirement, title, series, ylabel, note, peak=None, reference=None
):
    fig, ax = plt.subplots(figsize=(9.2, 4.9), layout="constrained")
    for (label, color, values), style in zip(series, ("-", "--", "-.")):
        ax.plot(
            range(24), values, label=label, color=color, linewidth=2, linestyle=style
        )
    if peak is not None:
        peak_label = f"Reference and modeled peak {peak}" if reference == peak else f"Modeled peak {peak}"
        ax.axvline(int(peak[:2]), color="#25353F", linestyle=":", label=peak_label)
    if reference is not None and reference != peak:
        ax.axvline(
            int(reference[:2]),
            color="#A35113",
            linestyle="--",
            label=f"Reference {reference}",
        )
    ticks = (0, 3, 6, 8, 10, 12, 15, 17, 19, 21, 23)
    ax.set_xticks(ticks, [HOUR_LABELS[hour] for hour in ticks])
    ax.set(xlabel="Hour of day", ylabel=ylabel, xlim=(0, 23), ylim=(0, None))
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    style_axes(ax)
    ax.legend(loc="upper left", fontsize=9)
    fig.suptitle(title, fontsize=15, fontweight="bold")
    ax.set_title(note, fontsize=9, loc="left", color="#45535D")
    artifacts.figure(fig, name, (requirement,), f"{title}. {note}.")


def snapshot(item, scenario, hour, method, field):
    return [
        float(item.snapshots[scenario, hour, method, pool][field])
        for pool in item.pools
    ]


def baseline_figures(artifacts, item, curves, totals, reference, peak):
    hours = tuple(map(hour_label, COMPARISON_HOURS))
    comparison_hours = tuple(dict.fromkeys((reference, peak)))
    base = {
        hour: snapshot(item, EXISTING_MIX, hour, "minimum_delay", "load_mbph")
        for hour in hours
    }
    sensitivity = {
        hour: {
            scenario: snapshot(item, scenario, hour, "minimum_delay", "load_mbph")
            for scenario in SCENARIO_ORDER
        }
        for hour in comparison_hours
    }
    common = (
        max(
            max(series)
            for series in (
                *base.values(),
                *(s for group in sensitivity.values() for s in group.values()),
            )
        )
        * 1.08
    )
    for hour, values in base.items():
        bar_figure(
            artifacts,
            f"baseline/minimum_delay_{hour[:2]}00.png",
            ("baseline_hours",),
            f"Minimum-delay pool traffic at {hour}",
            item.pools,
            [("Minimum delay", METHOD_COLORS[0], values)],
            "Traffic load (MBph)",
            note="Normal layout (K=35) | Existing profile mix",
            pools=True,
            limit=common,
            integer=True,
        )
    for hour, data in sensitivity.items():
        role = (
            "Reference and modeled peak"
            if reference == peak
            else "Reference" if hour == reference else "Modeled peak"
        )
        bar_figure(
            artifacts,
            f"baseline/scenario_loads_{hour[:2]}00.png",
            ("baseline_sensitivity",),
            f"Minimum-delay traffic by demand scenario at {hour}",
            item.pools,
            scenario_series(data),
            "Traffic load (MBph)",
            note=f"Normal layout (K=35) | {role}",
            pools=True,
            limit=common,
            integer=True,
        )
    baseline_table = {hour: {EXISTING_MIX: values} for hour, values in base.items()}
    baseline_table.update(sensitivity)
    artifacts.table(
        "baseline_pool_loads",
        ("baseline_hours", "baseline_sensitivity"),
        "Source values for the normal-layout minimum-delay figures.",
        ("hour", "traffic_scenario", "pool_id", "load_mbph"),
        (
            (hour, scenario, pool, value)
            for hour, data in baseline_table.items()
            for scenario, values in data.items()
            for pool, value in zip(item.pools, values)
        ),
    )
    line_figure(
        artifacts,
        "baseline/rrh_traffic_profiles.png",
        "profiles",
        "Hourly traffic profiles per RRH",
        [
            (profile.title(), color, [curves[profile, hour] for hour in HOUR_LABELS])
            for profile, color in zip(
                ("residential", "office", "mixed"), SCENARIO_COLORS
            )
        ],
        "Traffic per RRH (MBph)",
        "Residential, office, and mixed demand",
    )
    line_figure(
        artifacts,
        "baseline/network_daily_traffic.png",
        "network",
        "Total network traffic over 24 hours",
        [
            (
                "Existing profile mix",
                "#167757",
                [totals[EXISTING_MIX, hour] for hour in HOUR_LABELS],
            )
        ],
        "Total traffic (MBph)",
        "Existing profile mix summed across all 1,220 RRHs",
        peak,
        reference,
    )


def layout_figures(artifacts, layouts, reference, peak, adoption):
    means, histograms, sensitivity_rows = [], [], []
    rrh_counts, peak_loads, daily_means, sensitivities = {}, {}, {}, {}
    for name, item in layouts.items():
        rrh_counts[name] = {
            method: snapshot(item, EXISTING_MIX, adoption, method, "rrh_count")
            for method in METHODS
        }
        # Evaluate the adopted mapping at the modeled peak, including when policy adopts another hour.
        peak_loads[name] = {
            method: [
                float(item.fixed[method, peak, pool]["load_mbph"])
                for pool in item.pools
            ]
            for method in METHODS
        }
        daily_means[name] = {
            method: [
                mean(
                    float(item.fixed[method, hour, pool]["load_mbph"])
                    for hour in HOUR_LABELS
                )
                for pool in item.pools
            ]
            for method in METHODS
        }
        sensitivities[name] = {
            scenario: snapshot(
                item, scenario, reference, "traffic_balanced", "load_mbph"
            )
            for scenario in SCENARIO_ORDER
        }
    common = [
        1.08
        * max(
            value
            for group in sets.values()
            for series in group.values()
            for value in series
        )
        for sets in (rrh_counts, peak_loads, daily_means, sensitivities)
    ]
    distance_limit = (
        max(
            n
            for item in layouts.values()
            for counts in item.histograms.values()
            for n in counts
        )
        * 1.24
    )
    for name, item in layouts.items():
        label = label_layout(name)
        for datasets, path, req, title, ylabel, note, scale in (
            (
                rrh_counts,
                "balancing/rrh_counts",
                "assigned_counts",
                "Assigned RRHs by pool and method",
                "Assigned RRHs",
                f"{label} | Existing profile mix | Adoption hour {adoption}",
                common[0],
            ),
            (
                peak_loads,
                "balancing/peak_pool_load",
                "peak_load",
                f"Pool traffic at modeled peak {peak}",
                "Traffic load (MBph)",
                f"{label} | Fixed mappings, traffic adoption {adoption}",
                common[1],
            ),
            (
                daily_means,
                "balancing/mean_daily_pool_load",
                "daily_mean",
                "Mean hourly pool traffic over 24 hours",
                "Mean hourly traffic (MBph)",
                f"{label} | Arithmetic mean under fixed mappings",
                common[2],
            ),
        ):
            bar_figure(
                artifacts,
                f"{path}_k{LAYOUTS[name]}.png",
                (req,),
                title,
                item.pools,
                method_series(datasets[name]),
                ylabel,
                note=note,
                pools=True,
                limit=scale,
                integer=True,
            )
        bar_figure(
            artifacts,
            f"traffic_scenarios/balanced_sensitivity_k{LAYOUTS[name]}.png",
            ("sensitivity",),
            f"Traffic-balanced pool loads at {reference}",
            item.pools,
            scenario_series(sensitivities[name]),
            "Traffic load (MBph)",
            note=f"{label} | Reference-hour assignments solved separately",
            pools=True,
            limit=common[3],
            integer=True,
        )
        series = method_series(item.histograms)
        bar_figure(
            artifacts,
            f"distance_analysis/assigned_distance_k{LAYOUTS[name]}.png",
            ("distances",),
            "Distribution of assigned fronthaul link lengths",
            DISTANCE_BINS,
            [series[i] for i in (0, 2, 1)],
            "Assigned RRHs",
            note=f"{label} | Adoption hour {adoption} | 1,220 RRHs per method",
            xlabel="Assigned-link distance interval (km)",
            limit=distance_limit,
            integer=True,
        )
        histograms.extend(
            (name, method, interval, count)
            for method, values in item.histograms.items()
            for interval, count in zip(DISTANCE_BINS, values)
        )
        means.extend(
            (name, method, pool, value)
            for method, values in daily_means[name].items()
            for pool, value in zip(item.pools, values)
        )
        sensitivity_rows.extend(
            (name, reference, scenario, pool, value)
            for scenario, values in sensitivities[name].items()
            for pool, value in zip(item.pools, values)
        )
    artifacts.table(
        "assigned_link_distance_histograms",
        ("distances",),
        "Assigned-link counts by distance interval.",
        ("layout", "method", "distance_interval_km", "assigned_rrhs"),
        histograms,
    )
    artifacts.table(
        "mean_hourly_pool_loads",
        ("daily_mean",),
        "Arithmetic means of 24 hourly pool loads under fixed mappings.",
        ("layout", "method", "pool_id", "mean_hourly_load_mbph"),
        means,
    )
    artifacts.table(
        "traffic_balancing_sensitivity",
        ("sensitivity",),
        "Independently balanced demand scenarios at the reference hour.",
        ("layout", "hour", "traffic_scenario", "pool_id", "load_mbph"),
        sensitivity_rows,
    )


def cross_layout_figures(artifacts, layouts, peak, adoption):
    data = {}
    for name, item in layouts.items():
        for method in METHODS:
            row = item.summaries[EXISTING_MIX, adoption, method]
            peak_loads = [
                float(item.fixed[method, peak, pool]["load_mbph"])
                for pool in item.pools
            ]
            data[name, method] = {
                **row,
                "adoption_snapshot_max_pool_load_mbph": row["max_pool_load_mbph"],
                "peak_max_pool_load_mbph": max(peak_loads),
                "peak_hour": peak,
                "alternative_percent": 100
                * int(row["rrhs_with_alternative"])
                / int(row["rrh_count"]),
            }
    fields = tuple(next(iter(data.values())))
    artifacts.table(
        "cross_layout_comparison",
        ("cross_layout",),
        "All three methods on the adopted existing-mix mappings.",
        fields,
        (row.values() for row in data.values()),
    )
    categories = [f"{name.title()}\nK={k}" for name, k in LAYOUTS.items()]
    for filename, title, specs in (
        (
            "fairness_and_load",
            "Fairness and peak load by pool layout",
            (
                ("traffic_jain_fairness_index", "Traffic Jain index", 1.08),
                ("rrh_count_jain_fairness_index", "RRH-count Jain index", 1.08),
                ("peak_max_pool_load_mbph", "Maximum load (MBph)", None),
            ),
        ),
        (
            "link_tradeoffs",
            "Assigned-link performance and reassignment",
            (
                ("mean_distance_km", "Mean distance (km)", None),
                ("mean_rtt_us", "Mean RTT (microseconds)", None),
                ("reassigned_rrhs", "RRHs reassigned", None),
            ),
        ),
        (
            "coverage_and_alternatives",
            "Coverage and connection alternatives by pool layout",
            (
                ("forced_rrhs", "Single-option RRHs", None),
                ("alternative_percent", "RRHs with alternatives (%)", 108),
                ("coverage_percent", "Modeled coverage (%)", 108),
            ),
        ),
    ):
        fig, axes = plt.subplots(1, 3, figsize=(12, 4.8))
        fig.subplots_adjust(left=0.08, right=0.985, bottom=0.20, top=0.76, wspace=0.46)
        for ax, (field, ylabel, limit) in zip(axes, specs):
            by_method = {
                method: [float(data[name, method][field]) for name in LAYOUTS]
                for method in METHODS
            }
            axes_bars(
                ax,
                categories,
                method_series(by_method),
                ylabel,
                limit=limit,
                integer=field
                in {
                    "peak_max_pool_load_mbph",
                    "reassigned_rrhs",
                    "forced_rrhs",
                    "coverage_percent",
                    "alternative_percent",
                },
            )
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(
            handles,
            labels,
            loc="upper center",
            bbox_to_anchor=(0.5, 0.885),
            ncols=3,
            frameon=False,
            fontsize=9,
        )
        note = f"Fixed traffic mapping from {adoption} | Peak load evaluated at {peak}"
        fig.suptitle(title, y=0.96, fontsize=15, fontweight="bold")
        fig.supxlabel(note, y=0.04, fontsize=9, color="#45535D")
        artifacts.figure(
            fig,
            f"pool_comparison/{filename}.png",
            ("cross_layout",),
            f"{title}. {note}.",
        )
    return data


def write_report(artifacts, manifest, cross, peak, reference, adoption, total):
    path = artifacts.add(
        "engineering_summary.md",
        ("cross_layout", "hour_changes", "provisioning"),
        "Engineering findings, limitations, figure captions, and table references.",
    )
    lines = [
        "# C-RAN fronthaul load balancing",
        "",
        "## Experimental setup",
        "",
        f"The frozen Barcelona-area scenario contains {manifest['rrh_count']:,} RRHs and "
        f"{manifest['distinct_candidate_sites']} candidate coordinates. Each link has a maximum distance of "
        f"{manifest['constraints']['max_distance_km_inclusive']:g} km and a propagation RTT strictly below "
        f"{manifest['constraints']['max_rtt_us_exclusive']:g} microseconds. Pool processing is unlimited in the assignment model.",
        "",
        manifest["inputs"]["traffic_config"]["curve_source"]["description"],
        "",
        f"The reference hour is {reference}. The existing-mix demand peaks at {peak} ({total:,.0f} MBph). "
        f"The traffic-balancing mapping is adopted at {adoption} and held fixed for 24 hours. The reassignment table compares "
        "separately computed theoretical mappings. Per-pool 24-hour means are the arithmetic means of the 24 hourly loads on fixed mappings.",
        "",
        "## Assignment methods",
        "",
        "Minimum delay selects the nearest feasible pool. RRH-count balancing assigns single-option RRHs first and then "
        "selects the feasible pool with the lowest current count. Traffic-load balancing uses the same forced assignments "
        "and chooses the feasible pool with the lowest projected load after prioritizing constrained and higher-demand RRHs. "
        "Both balancing methods are greedy and produce locally determined assignments.",
        "",
        "## Comparative findings",
        "",
        "Results use the existing mix and adopted mappings. Peak pool loads are evaluated at the modeled network peak. "
        "Jain indices closer to 1 indicate more equal pool loads or counts.",
        "",
        "| Layout | Method | Traffic Jain at adoption | RRH-count Jain | Peak maximum (MBph) | Mean distance (km) | Mean RTT (microseconds) | Reassigned RRHs |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for (name, method), row in cross.items():
        lines.append(
            f"| {label_layout(name)} | {METHOD_LABELS[method]} | {float(row['traffic_jain_fairness_index']):.4f} | "
            f"{float(row['rrh_count_jain_fairness_index']):.4f} | {row['peak_max_pool_load_mbph']:,.0f} | "
            f"{float(row['mean_distance_km']):.3f} | {float(row['mean_rtt_us']):.2f} | {int(row['reassigned_rrhs']):,} |"
        )
    lines.extend(
        (
            "",
            "| Layout | Modeled coverage (%) | Single-option RRHs | RRHs with alternatives (%) | Worst single-pool loss of feasibility (RRHs) |",
            "| --- | ---: | ---: | ---: | ---: |",
        )
    )
    for name in LAYOUTS:
        row = cross[name, "minimum_delay"]
        lines.append(
            f"| {label_layout(name)} | {float(row['coverage_percent']):.1f} | {row['forced_rrhs']} | "
            f"{row['alternative_percent']:.2f} | {row['max_rrhs_losing_coverage_on_single_pool_failure']} |"
        )
    lines.append("")
    for name in LAYOUTS:
        baseline = cross[name, "minimum_delay"]
        count = cross[name, "count_balanced"]
        traffic = cross[name, "traffic_balanced"]
        winning_method = max(
            METHODS,
            key=lambda method: float(
                cross[name, method]["traffic_jain_fairness_index"]
            ),
        )
        lines.append(
            f"- **{label_layout(name)}.** {METHOD_LABELS[winning_method]} had the highest traffic Jain index at adoption. "
            f"Traffic balancing changed the peak maximum from {baseline['peak_max_pool_load_mbph']:,.0f} to "
            f"{traffic['peak_max_pool_load_mbph']:,.0f} MBph and mean distance from "
            f"{float(baseline['mean_distance_km']):.3f} to {float(traffic['mean_distance_km']):.3f} km. "
            f"Count balancing reassigned {count['reassigned_rrhs']} RRHs and traffic balancing reassigned {traffic['reassigned_rrhs']}."
        )
    lines.extend(
        (
            "",
            "## Interpretation and limitations",
            "",
            "The 20-pool case uses a minimum candidate-site cover. The normal case reuses the final Phase 2 layout. "
            "The 50-pool case uses a fixed farthest-first prefix. Comparisons involving the 20-pool case combine site placement and pool count. "
            "Alternative links indicate modeled coverage options. Operational resilience also depends on route independence, spare processing resources, and failover.",
            "",
            "MBph expresses hourly demand. Processing-card provisioning requires an approved conversion and equipment model. "
            "The daily network, assigned-distance, and mean-pool-load plots follow the assignment's written descriptions of thesis Figures 4.21, 4.3, and 4.4. "
            "See the requirement checklist for the mapping to assignment pages 1 and 2 and Stage 5B.",
            "",
            "## Figures and tables",
            "",
        )
    )
    lines.extend(
        f"- [{item['path']}]({item['path']}) - {item['caption']}"
        for item in artifacts.items
        if item["path"].endswith((".csv", ".png"))
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_report(results_dir: Path, output_dir: Path):
    source, manifest, _, layouts, curves, totals = load_report_data(results_dir)
    peak = manifest["modeled_peak"]["hour"]
    adoption = manifest["adoption"]["hour"]
    reference = manifest["designated_reference_hour"]
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as temporary:
        staging = Path(temporary)
        artifacts = Artifacts(staging)
        baseline_figures(artifacts, layouts["normal"], curves, totals, reference, peak)
        layout_figures(artifacts, layouts, reference, peak, adoption)
        cross = cross_layout_figures(artifacts, layouts, peak, adoption)
        changes = [
            (name, *row.values())
            for name, item in layouts.items()
            for row in item.changes
        ]
        artifacts.table(
            "hourly_assignment_changes",
            ("hour_changes",),
            "Theoretical RRH changes and percentages between modeled hours. The adopted mapping is fixed for daily evaluation.",
            ("layout", *layouts["normal"].changes[0]),
            changes,
        )
        checklist = artifacts.add(
            "tables/reporting_checklist.csv",
            (),
            "Reporting requirements and associated artifacts.",
        )
        write_report(
            artifacts,
            manifest,
            cross,
            peak,
            reference,
            adoption,
            totals[EXISTING_MIX, peak],
        )
        # Include narrative evidence and scope limitations in the same traceability table.
        write_csv(
            checklist,
            ("requirement_id", "requirement", "status", "artifact_paths"),
            (
                (
                    key,
                    description,
                    "capacity model required" if key == "provisioning" else "generated",
                    " | ".join(
                        item["path"]
                        for item in artifacts.items
                        if key in item["requirements"]
                    ),
                )
                for key, description in REQUIREMENTS.items()
            ),
        )
        inventory = artifacts.add(
            "manifest.json", (), "Artifact inventory and input checksums."
        )
        metadata = {
            "figure_dpi": DPI,
            "traffic_unit": manifest["unit"],
            "modeled_peak": peak,
            "reference_hour": reference,
            "adoption_hour": adoption,
            "curve_source": manifest["inputs"]["traffic_config"]["curve_source"],
            "input_sha256": source.hashes,
            "requirements": REQUIREMENTS,
            "artifacts": artifacts.items,
        }
        inventory.write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        for item in artifacts.items:
            target = output_dir / item["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            (staging / item["path"]).replace(target)
        # These hourly comparison filenames can change when the reference or peak changes.
        current = {item["path"] for item in artifacts.items}
        for hour in HOUR_LABELS:
            figure = f"baseline/scenario_loads_{hour[:2]}00.png"
            if figure not in current:
                (output_dir / figure).unlink(missing_ok=True)
    return metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        metadata = generate_report(RESULTS, OUTPUT)
    except (OSError, ValueError, KeyError, csv.Error) as error:
        parser.exit(1, f"Report generation failed. {error}\n")
    print(f"Wrote {len(metadata['artifacts'])} artifacts to {OUTPUT}.")


if __name__ == "__main__":
    main()
