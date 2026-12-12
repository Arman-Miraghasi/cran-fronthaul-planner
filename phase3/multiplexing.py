"""Task 6: fixed daily assignments and traffic-based multiplexing gain."""
import argparse
import csv
from collections import Counter
from pathlib import Path
from statistics import mean

from settings import PROJECT_DIR, RRHS_FILE, MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US
from .assignment import balance_rrh_counts, balance_traffic_load
from .count_balancing import BASELINE
from .pool_scenarios import experiment_layouts
from .traffic import HOURS, hour_label, load_traffic_model, read_traffic_rrhs
from .traffic_balancing import EXISTING_MIX, prepare_demand


def totals(mapping, curves, pools):
    loads = {p: [0] * 24 for p in pools}
    for i, link in mapping.items():
        for h in HOURS:
            loads[link.pool_id][h] += curves[i][h]
    return loads


def improve(layout, initial, curves):
    """Best improving single move. A round changes the whole day's mapping."""
    assignment = dict(initial)
    loads = totals(assignment, curves, layout.pool_ids)
    counts = Counter(link.pool_id for link in assignment.values())
    cap = max(map(max, loads.values()))
    moves = []
    while True:
        best = None
        for i, old in assignment.items():
            src = old.pool_id
            if counts[src] <= 1:
                continue
            q = curves[i]
            remaining = max(loads[src][h] - q[h] for h in HOURS)
            for link in layout.options_by_rrh[i]:
                dst = link.pool_id
                if dst == src:
                    continue
                new_peak = max(loads[dst][h] + q[h] for h in HOURS)
                if new_peak > cap:
                    continue
                reduction = max(loads[src]) + max(loads[dst]) - remaining - new_peak
                rank = (reduction, old.distance_km - link.distance_km, i, dst)
                if reduction > 0 and (best is None or rank > best[0]):
                    best = rank, link
        if best is None:
            return assignment, moves
        (reduction, _, i, dst), link = best
        src = assignment[i].pool_id
        for h in HOURS:
            loads[src][h] -= curves[i][h]
            loads[dst][h] += curves[i][h]
        counts[src] -= 1
        counts[dst] += 1
        assignment[i] = link
        moves.append((i, src, dst, reduction))


def write(path, data):
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)


def run(output):
    model = load_traffic_model(PROJECT_DIR / 'task5.yaml')
    rrhs = read_traffic_rrhs(BASELINE / RRHS_FILE)
    demands, network, _, hour, _ = prepare_demand(model, rrhs)
    curves = {r.record_id: model.profiles[r.traffic_profile] for r in rrhs}
    profile = {r.record_id: r.traffic_profile for r in rrhs}
    dedicated = sum(map(max, curves.values()))
    summary, pools, changes, assigned = [], [], [], []
    for _, sites, layout, _, _ in experiment_layouts(BASELINE, rrhs, PROJECT_DIR / 'task5_k20.txt'):
        k = len(sites)
        ids, graph = layout.pool_ids, layout.options_by_rrh
        tb = balance_traffic_load(ids, graph, demands[EXISTING_MIX, hour]).assignments
        mg, moves = improve(layout, tb, curves)
        for step, (i, src, dst, delta) in enumerate(moves, 1):
            changes.append(dict(k=k, step=step, record_id=i, profile=profile[i], source=src,
                                destination=dst, reduction_mbph=delta))
        for i, link in sorted(mg.items()):
            assigned.append(dict(k=k, record_id=i, profile=profile[i], tb_pool=tb[i].pool_id,
                                 mg_pool=link.pool_id, km=link.distance_km, rtt_us=link.round_trip_delay_us))
        methods = dict(MD=layout.nearest_assignments, CB=balance_rrh_counts(ids, graph), TB=tb, MG=mg)
        for method, mapping in methods.items():
            if mapping.keys() != curves.keys() or any(
                link not in graph[i] or link.distance_km > MAX_LINK_DISTANCE_KM
                or link.round_trip_delay_us >= MAX_ROUND_TRIP_DELAY_US for i, link in mapping.items()
            ):
                raise ValueError(f'Invalid assignment for {k} {method}')
            loads = totals(mapping, curves, ids)
            if any(sum(v[h] for v in loads.values()) != network[h] for h in HOURS):
                raise ValueError('Hourly demand was not conserved')
            pooled = sum(map(max, loads.values()))
            if not max(network) <= pooled <= dedicated:
                raise ValueError('Invalid peak capacity')
            for p, v in loads.items():
                members = [i for i in mapping if mapping[i].pool_id == p]
                d = sum(max(curves[i]) for i in members)
                if not 0 < max(v) <= d:
                    raise ValueError('Invalid or empty pool')
                pools.append(dict(k=k, method=method, pool=p, rrhs=len(members), dedicated_mbph=d,
                                  pooled_mbph=max(v), gain=d/max(v), peak_hour=hour_label(v.index(max(v)))))
            summary.append(dict(k=k, method=method, dedicated_mbph=dedicated, pooled_mbph=pooled,
                                gain=dedicated/pooled, saving_pct=100*(1-pooled/dedicated),
                                gap_mbph=pooled-max(network), busiest_mbph=max(map(max, loads.values())),
                                mean_km=mean(x.distance_km for x in mapping.values()),
                                max_km=max(x.distance_km for x in mapping.values()),
                                max_rtt_us=max(x.round_trip_delay_us for x in mapping.values()),
                                changed_vs_tb=sum(mapping[i] != tb[i] for i in mapping)))
    output.mkdir(parents=True, exist_ok=True)
    for name, data in [('network', summary), ('pools', pools), ('mg_assignments', assigned)]:
        write(output / (name+'.csv'), data)
    with (output / 'moves.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, 'k step record_id profile source destination reduction_mbph'.split(),
                                lineterminator='\n')
        writer.writeheader()
        writer.writerows(changes)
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=PROJECT_DIR / 'results' / 'task6')
    target = parser.parse_args().output
    results, details = run(target)
    plot(target, results, details)
    print(f'Wrote Task 6 results to {target}')
