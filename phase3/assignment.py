"""Deterministic RRH assignment on a fixed feasible graph."""

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite


@dataclass(frozen=True)
class Connection:
    pool_id: str
    distance_km: float
    round_trip_delay_us: float


def balance_rrh_counts(pool_ids, options_by_rrh):
    """Assign one connection per RRH from the validated feasible graph."""
    counts = dict.fromkeys(pool_ids, 0)
    assignments = {}
    ordered_rrhs = sorted(options_by_rrh, key=lambda rrh: (len(options_by_rrh[rrh]), rrh))
    # Single-option RRHs come first and initialize the forced counts.
    for rrh_id in ordered_rrhs:
        options = options_by_rrh[rrh_id]
        if not options:
            raise ValueError(f"RRH {rrh_id} has no feasible pool.")
        link = min(options, key=lambda option: (
            counts[option.pool_id], option.distance_km, option.pool_id,
        ))
        assignments[rrh_id] = link
        counts[link.pool_id] += 1
    return assignments


@dataclass(frozen=True)
class TrafficAssignment:
    assignments: dict[str, Connection]
    mandatory_loads_mbph: dict[str, float]


def balance_traffic_load(pool_ids, options_by_rrh, demand_mbph):
    """Greedily minimize projected pool load on the validated feasible graph."""
    if demand_mbph.keys() != options_by_rrh.keys():
        raise ValueError("Traffic demand must cover exactly the RRHs in the feasible graph.")
    demand = {}
    for rrh_id, value in demand_mbph.items():
        if type(value) not in (int, float) or not isfinite(value) or value < 0:
            raise ValueError(f"Traffic demand for {rrh_id} must be finite and nonnegative.")
        # Decimal-valued profiles should produce exact ties, even after repeated additions.
        demand[rrh_id] = Fraction(str(value))

    loads = dict.fromkeys(pool_ids, Fraction(0))
    assignments = {}
    flexible = []
    for rrh_id, options in options_by_rrh.items():
        if not options:
            raise ValueError(f"RRH {rrh_id} has no feasible pool.")
        if len(options) == 1:
            assignments[rrh_id] = options[0]
            loads[options[0].pool_id] += demand[rrh_id]
        else:
            flexible.append(rrh_id)
    mandatory = {pool: float(load) for pool, load in loads.items()}

    flexible.sort(key=lambda rrh_id: (len(options_by_rrh[rrh_id]), -demand[rrh_id], rrh_id))
    for rrh_id in flexible:
        current_demand = demand[rrh_id]
        link = min(options_by_rrh[rrh_id], key=lambda option: (
            loads[option.pool_id] + current_demand, option.distance_km, option.pool_id,
        ))
        assignments[rrh_id] = link
        loads[link.pool_id] += current_demand
    return TrafficAssignment(assignments, mandatory)
