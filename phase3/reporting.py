"""Write Phase 3 traffic tables, provenance, and figures."""

import csv
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from matplotlib.ticker import StrMethodFormatter

from plot_bbu_results import TRAFFIC_COLORS, plt, save_figure, style_axes

from .traffic import (
    COMPARISON_HOURS,
    HOURS,
    SCENARIOS,
    UNIT,
    find_peak_hour,
    hour_label,
    read_traffic_rrhs,
)

SCENARIO_LABELS = {
    "existing_mix": "Existing profile mix",
    "all_residential": "All residential",
    "all_office": "All office",
}


def write_csv(path, headers, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def plot_hourly_series(path, series, title, ylabel, note, peak_hour=None):
    fig, ax = plt.subplots(figsize=(9.2, 4.9), layout="constrained")
    styles = ("-", "--", "-.")
    for (label, values, color), linestyle in zip(series, styles):
        ax.plot(HOURS, values, label=label, color=color, linestyle=linestyle, linewidth=2)
    if peak_hour is not None:
        ax.axvline(
            peak_hour, color="#505b65", linestyle=":", label=f"Existing mix peak {hour_label(peak_hour)}"
        )
    ticks = (0, 3, 6, 8, 10, 12, 15, 17, 19, 21, 23)
    ax.set_xticks(ticks, [hour_label(hour) for hour in ticks])
    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,g}"))
    ax.set(xlim=(0, 23), ylim=(0, None), xlabel="Hour of day", ylabel=ylabel)
    fig.suptitle(title)
    ax.set_title(note, loc="left", fontsize=9)
    ax.legend(loc="upper left", frameon=False)
    style_axes(ax)
    save_figure(fig, path)


def plot_traffic_comparison(path, categories, series, title, xlabel, ylabel, *, by_pool=False):
    fig, ax = plt.subplots(figsize=(15, 5) if by_pool else (8, 4.5), layout="constrained")
    spacing = 0.25
    positions = range(len(categories))
    colors = (TRAFFIC_COLORS["residential"], TRAFFIC_COLORS["office"], TRAFFIC_COLORS["mixed"])
    for offset, ((label, values), color) in enumerate(zip(series, colors), start=-1):
        ax.bar([x + offset * spacing for x in positions], values, width=spacing, label=label, color=color)
    if by_pool:
        ax.set_xticks(positions, categories, rotation=55, ha="right", fontsize=8)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    else:
        ax.set_xticks(positions, categories)
    ax.set(xlabel=xlabel, ylabel=ylabel, ylim=(0, None if by_pool else 1.08))
    ax.set_title(title, loc="left")
    ax.legend(frameon=False)
    style_axes(ax)
    ax.xaxis.grid(False)
    save_figure(fig, path)


def export_traffic_model(model, scenario_path: Path, output_dir: Path):
    rrhs = read_traffic_rrhs(scenario_path)
    network = model.network_demands(rrhs)
    existing_load = network["existing_mix"]
    peak = find_peak_hour(existing_load)
    reference = model.reference_hour(peak)
    profile_counts = Counter(rrh.traffic_profile for rrh in rrhs)
    metadata = {
        "unit": UNIT,
        "unit_definition": "Megabytes per hour",
        "profile_values_basis": "MBph per RRH",
        "network_values_basis": "Sum of MBph across all RRHs",
        "curve_source": model.curve_source,
        "hour_index_order": [hour_label(hour) for hour in HOURS],
        "profiles": model.profiles,
        "rrh_count": len(rrhs),
        "rrh_profile_counts": {profile: profile_counts[profile] for profile in model.profiles},
        "rrh_source": {
            "filename": scenario_path.name,
            "sha256": sha256(scenario_path.read_bytes()).hexdigest(),
        },
        "scenario_profile_overrides": SCENARIOS,
        "comparison_hours": [hour_label(hour) for hour in COMPARISON_HOURS],
        "modeled_peak": {
            "scenario": "existing_mix",
            "hour": hour_label(peak),
            "load_mbph": existing_load[peak],
            "tie_break": "earliest_hour",
        },
        "reference_hour": {
            "policy": model.reference_policy,
            "designated": hour_label(model.designated_hour),
            "selected": hour_label(reference),
        },
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as directory:
        staging = Path(directory)
        write_csv(
            staging / "hourly_profiles.csv",
            ("hour", *(f"{profile}_mbph_per_rrh" for profile in model.profiles)),
            (
                (hour_label(hour), *(values[hour] for values in model.profiles.values()))
                for hour in HOURS
            ),
        )
        write_csv(
            staging / "hourly_network_loads.csv",
            ("hour", "total_network_load_mbph", "is_modeled_peak", "is_reference_hour"),
            ((hour_label(hour), existing_load[hour], hour == peak, hour == reference) for hour in HOURS),
        )
        write_csv(
            staging / "scenario_comparison.csv",
            ("hour", *(f"{scenario}_mbph" for scenario in SCENARIOS), "is_comparison_hour"),
            (
                (hour_label(hour), *(loads[hour] for loads in network.values()), hour in COMPARISON_HOURS)
                for hour in HOURS
            ),
        )
        note = f"Curve source: {model.curve_source['status'].replace('_', ' ')}"
        plot_hourly_series(
            staging / "traffic_profiles.png",
            ((profile.title(), values, TRAFFIC_COLORS[profile]) for profile, values in model.profiles.items()),
            "24-hour RRH traffic profiles",
            "Traffic per RRH (MBph)",
            note,
        )
        plot_hourly_series(
            staging / "network_traffic.png",
            (
                (SCENARIO_LABELS[scenario], loads, TRAFFIC_COLORS[SCENARIOS[scenario] or "mixed"])
                for scenario, loads in network.items()
            ),
            "24-hour network traffic",
            "Total network traffic (MBph)",
            f"{note} | {len(rrhs):,} RRHs in each scenario",
            peak_hour=peak,
        )
        (staging / "metadata.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        for path in sorted(staging.iterdir()):
            path.replace(output_dir / path.name)
    return metadata
