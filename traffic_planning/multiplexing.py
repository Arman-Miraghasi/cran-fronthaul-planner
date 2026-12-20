"""Compare fixed daily assignments by their traffic-based multiplexing gain."""

import argparse
from collections import Counter
from decimal import Decimal
from math import isclose
from pathlib import Path
from statistics import mean

from settings import MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US, PROJECT_DIR, RRHS_FILE

from . import PUBLISHED_FEW_SITES, TRAFFIC_CONFIG
from .assignment import balance_rrh_counts, balance_traffic_load
from .count_balancing import BASELINE
from .pool_scenarios import experiment_layouts
from .reporting import write_csv
from .traffic import HOURS, hour_label, load_traffic_model, read_traffic_rrhs
from .traffic_balancing import EXISTING_MIX, prepare_demand


def totals(mapping, curves, pools):
    loads = {pool: [0] * len(HOURS) for pool in pools}
    for rrh, link in mapping.items():
        for hour in HOURS:
            loads[link.pool_id][hour] += curves[rrh][hour]
    return loads


def improve(layout, initial, curves):
    """Apply the best feasible single move until the sum of pool peaks cannot improve."""
    assignment = dict(initial)
    loads = totals(assignment, curves, layout.pool_ids)
    counts = Counter(link.pool_id for link in assignment.values())
    cap = max(map(max, loads.values()))
    moves = []
    while True:
        best = None
        peaks = {pool: max(daily) for pool, daily in loads.items()}
        for rrh, old in assignment.items():
            source = old.pool_id
            if counts[source] <= 1:
                continue
            demand = curves[rrh]
            remaining = max(loads[source][hour] - demand[hour] for hour in HOURS)
            for link in layout.options_by_rrh[rrh]:
                destination = link.pool_id
                if destination == source:
                    continue
                new_peak = max(loads[destination][hour] + demand[hour] for hour in HOURS)
                if new_peak > cap:
                    continue
                reduction = peaks[source] + peaks[destination] - remaining - new_peak
                rank = (reduction, old.distance_km - link.distance_km, rrh, destination)
                if reduction > 0 and (best is None or rank > best[0]):
                    best = rank, link
        if best is None:
            return assignment, moves

        (reduction, _, rrh, destination), link = best
        source = assignment[rrh].pool_id
        for hour in HOURS:
            loads[source][hour] -= curves[rrh][hour]
            loads[destination][hour] += curves[rrh][hour]
        counts[source] -= 1
        counts[destination] += 1
        assignment[rrh] = link
        moves.append((rrh, source, destination, reduction))


def number(value):
    """Export exact integer MBph values and retain fractions where present."""
    return int(value) if value == int(value) else float(value)


def run(output, *, baseline=BASELINE, config=TRAFFIC_CONFIG, few_sites=PUBLISHED_FEW_SITES):
    model = load_traffic_model(config)
    rrhs = read_traffic_rrhs(baseline / RRHS_FILE)
    demands, network, _, adoption, _ = prepare_demand(model, rrhs)
    # Exact daily arithmetic keeps the local search from taking round-off moves.
    profiles = {name: tuple(Decimal(str(value)) for value in values) for name, values in model.profiles.items()}
    profile = {rrh.record_id: rrh.traffic_profile for rrh in rrhs}
    curves = {rrh: profiles[name] for rrh, name in profile.items()}
    exact_network = [sum(curve[hour] for curve in curves.values()) for hour in HOURS]
    if any(not isclose(exact, modeled) for exact, modeled in zip(exact_network, network)):
        raise ValueError("The fixed-day demand differs from the traffic model.")
    network_peak = max(exact_network)
    individual_peaks = {rrh: max(curve) for rrh, curve in curves.items()}
    dedicated = sum(individual_peaks.values())
    summary, pools, changes, assigned = [], [], [], []
    for _, sites, layout, _, _ in experiment_layouts(baseline, rrhs, few_sites):
        k = len(sites)
        ids, graph = layout.pool_ids, layout.options_by_rrh
        traffic = balance_traffic_load(ids, graph, demands[EXISTING_MIX, adoption]).assignments
        optimized, moves = improve(layout, traffic, curves)
        for step, (rrh, source, destination, reduction) in enumerate(moves, 1):
            changes.append((k, step, rrh, profile[rrh], source, destination, number(reduction)))
        for rrh, link in sorted(optimized.items()):
            assigned.append(dict(k=k, record_id=rrh, profile=profile[rrh], tb_pool=traffic[rrh].pool_id,
                                 mg_pool=link.pool_id, km=link.distance_km, rtt_us=link.round_trip_delay_us))
        methods = {
            "MD": layout.nearest_assignments,
            "CB": balance_rrh_counts(ids, graph),
            "TB": traffic,
            "MG": optimized,
        }
        for method, mapping in methods.items():
            if mapping.keys() != curves.keys() or any(
                link not in graph[rrh] or link.distance_km > MAX_LINK_DISTANCE_KM
                or link.round_trip_delay_us >= MAX_ROUND_TRIP_DELAY_US for rrh, link in mapping.items()
            ):
                raise ValueError(f"Invalid assignment for K={k}, {method}.")
            loads = totals(mapping, curves, ids)
            if any(sum(daily[hour] for daily in loads.values()) != exact_network[hour] for hour in HOURS):
                raise ValueError("Hourly demand was not conserved.")
            pooled = sum(map(max, loads.values()))
            if not network_peak <= pooled <= dedicated:
                raise ValueError("Invalid peak capacity.")
            counts = Counter(link.pool_id for link in mapping.values())
            dedicated_by_pool = Counter()
            for rrh, link in mapping.items():
                dedicated_by_pool[link.pool_id] += individual_peaks[rrh]
            for pool, daily in loads.items():
                pool_dedicated, pool_peak = dedicated_by_pool[pool], max(daily)
                if not counts[pool] or pool_peak > pool_dedicated:
                    raise ValueError(f"Invalid or empty pool {pool} for K={k}, {method}.")
                pools.append(dict(k=k, method=method, pool=pool, rrhs=counts[pool],
                                  dedicated_mbph=number(pool_dedicated), pooled_mbph=number(pool_peak),
                                  gain=float(pool_dedicated / pool_peak) if pool_peak else 1.0,
                                  peak_hour=hour_label(daily.index(pool_peak))))
            summary.append(dict(k=k, method=method, dedicated_mbph=number(dedicated), pooled_mbph=number(pooled),
                                gain=float(dedicated / pooled) if pooled else 1.0,
                                saving_pct=100 * (1 - float(pooled / dedicated)) if dedicated else 0.0,
                                gap_mbph=number(pooled - network_peak), busiest_mbph=number(max(map(max, loads.values()))),
                                mean_km=mean(link.distance_km for link in mapping.values()),
                                max_km=max(link.distance_km for link in mapping.values()),
                                max_rtt_us=max(link.round_trip_delay_us for link in mapping.values()),
                                changed_vs_tb=sum(mapping[rrh] != traffic[rrh] for rrh in mapping)))
    output.mkdir(parents=True, exist_ok=True)
    for name, records in (("network", summary), ("pools", pools), ("mg_assignments", assigned)):
        write_csv(output / f"{name}.csv", tuple(records[0]), (row.values() for row in records))
    write_csv(output / "moves.csv", ("k", "step", "record_id", "profile", "source", "destination", "reduction_mbph"), changes)
    return summary, pools


def plot(output, summary, pools):
    import matplotlib.pyplot as plt
    colors = dict(MD='#275580', CB='#D57A1A', TB='#008575', MG='#803F8F')
    fig, axes = plt.subplots(3, 1, figsize=(9, 6), constrained_layout=True, sharey=True)
    for ax, k in zip(axes, (20, 35, 50)):
        for j, (m, color) in enumerate(colors.items()):
            data = [r for r in pools if r['k'] == k and r['method'] == m]
            ax.scatter([int(r['pool'].split('_')[-1]) + (j-1.5)*.17 for r in data],
                       [r['gain'] for r in data], color=color, label=m, marker='os^D'[j], s=15)
        ax.set_xticks([1]+list(range(5, k+1, 5)))
        ax.set_ylabel(f'K = {k}\nGain')
        ax.grid(axis='y', alpha=.2)
    axes[0].legend(ncol=4, loc='lower center', bbox_to_anchor=(.5, 1), frameon=False)
    axes[-1].set_xlabel('Pool ID within each layout')
    fig.savefig(output / 'pool_gain.png', dpi=200)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 3.2), constrained_layout=True)
    for j, (m, color) in enumerate(colors.items()):
        data = [r for r in summary if r['method'] == m]
        bars = ax.bar([i+(j-1.5)*.2 for i in range(3)], [r['gap_mbph']/1000 for r in data],
                      color=color, width=.19, label=m)
        ax.bar_label(bars, fmt='%.1f', padding=3)
    ax.set_xticks(range(3), ['20 pools', '35 pools', '50 pools'])
    ax.set_ylabel('Capacity above lower bound (GB/h)')
    ax.set_ylim(0, max(1, ax.get_ylim()[1]*1.15))
    ax.legend(ncol=4, frameon=False, loc='upper left')
    fig.savefig(output / 'gap.png', dpi=200)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=TRAFFIC_CONFIG)
    parser.add_argument("--few-sites", type=Path, default=PUBLISHED_FEW_SITES)
    parser.add_argument("--output", type=Path, default=PROJECT_DIR / "results" / "multiplexing")
    args = parser.parse_args()
    summary, pools = run(args.output, config=args.config, few_sites=args.few_sites)
    plot(args.output, summary, pools)
    print(f"Wrote multiplexing results to {args.output}")


if __name__ == "__main__":
    main()
