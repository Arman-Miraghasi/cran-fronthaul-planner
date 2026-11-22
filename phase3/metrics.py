"""Summarize fixed-layout assignments using pool counts and selected links."""

from collections import Counter
from math import ceil, fsum, isclose
from statistics import mean, pstdev


def pool_counts(pool_ids, assignments):
    counts = Counter(link.pool_id for link in assignments.values())
    return {pool_id: counts[pool_id] for pool_id in pool_ids}


def summarize_counts(layout, assignments, counts):
    distances = sorted(link.distance_km for link in assignments.values())
    delays = [link.round_trip_delay_us for link in assignments.values()]
    loads = tuple(counts.values())
    average = mean(loads)
    deviation = pstdev(loads)
    reassigned = sum(
        link.pool_id != layout.nearest_assignments[rrh_id].pool_id
        for rrh_id, link in assignments.items()
    )
    return {
        "rrh_count": len(assignments),
        "pool_count": len(loads),
        "coverage_percent": 100 * len(assignments) / len(layout.options_by_rrh),
        "min_rrhs_per_pool": min(loads),
        "max_rrhs_per_pool": max(loads),
        "mean_rrhs_per_pool": average,
        "stddev_rrhs_per_pool": deviation,
        "coefficient_of_variation": deviation / average,
        "jain_fairness_index": sum(loads) ** 2 / (len(loads) * sum(load ** 2 for load in loads)),
        "reassigned_rrhs": reassigned,
        "reassigned_percent": 100 * reassigned / len(assignments),
        "mean_distance_km": mean(distances),
        "max_distance_km": distances[-1],
        "p95_distance_km": distances[ceil(0.95 * len(distances)) - 1],
        "mean_rtt_us": mean(delays),
        "max_rtt_us": max(delays),
        "forced_rrhs": sum(len(options) == 1 for options in layout.options_by_rrh.values()),
    }


def pool_traffic_loads(pool_ids, assignments, demand_mbph):
    if assignments.keys() != demand_mbph.keys():
        raise ValueError("Assignments and traffic demand must cover the same RRHs.")
    demands_by_pool = {pool_id: [] for pool_id in pool_ids}
    for rrh_id, link in assignments.items():
        demands_by_pool[link.pool_id].append(demand_mbph[rrh_id])
    return {pool_id: fsum(values) for pool_id, values in demands_by_pool.items()}


def summarize_traffic(pool_loads, network_demand_mbph):
    loads = tuple(pool_loads.values())
    total = fsum(loads)
    if not isclose(total, network_demand_mbph, rel_tol=1e-12):
        raise ValueError("Assigned pool traffic does not match network demand.")
    peak = max(loads)
    average = mean(loads)
    deviation = pstdev(loads)
    if peak:
        scaled = [load / peak for load in loads]
        fairness = fsum(scaled) ** 2 / (len(scaled) * fsum(load ** 2 for load in scaled))
    else:
        fairness = 1.0  # Equal zero loads have perfect balance by convention.
    return {
        "min_pool_load_mbph": min(loads),
        "max_pool_load_mbph": peak,
        "mean_pool_load_mbph": average,
        "stddev_pool_load_mbph": deviation,
        "traffic_coefficient_of_variation": deviation / average if average else 0.0,
        "traffic_jain_fairness_index": fairness,
        "total_pool_load_mbph": total,
        "network_demand_mbph": network_demand_mbph,
        "load_residual_mbph": total - network_demand_mbph,
    }


def changed_rrh_ids(before, after):
    if before.keys() != after.keys():
        raise ValueError("Compared assignments must cover the same RRHs.")
    return {rrh_id for rrh_id, link in before.items() if link.pool_id != after[rrh_id].pool_id}
