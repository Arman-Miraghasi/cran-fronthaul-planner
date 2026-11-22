"""Validate and load a fixed layout and its Phase 2 nearest-pool baseline."""

import csv
from dataclasses import dataclass
from math import isclose, isfinite
from pathlib import Path

from select_bbu_pools import (
    FEASIBLE_LINKS_FILE,
    POOL_CATEGORIES,
    candidate_indices,
    distance_km,
    farthest_first,
    fits_link_limits,
    pool_id,
    read_rrhs,
    round_trip_delay_us,
)
from settings import ASSIGNMENTS_FILE, MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US, POOLS_FILE, RRHS_FILE

from .assignment import Connection


@dataclass(frozen=True)
class FixedLayout:
    pool_ids: tuple[str, ...]
    options_by_rrh: dict[str, tuple[Connection, ...]]
    nearest_assignments: dict[str, Connection]


def read_rows(path, required):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        headers = reader.fieldnames or []
        if not required.issubset(headers) or len(headers) != len(set(headers)):
            raise ValueError(f"Missing or duplicate columns in {path.name}.")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed record in {path.name} on line {reader.line_num}.")
            yield row


def read_active_pools(path, rrh_points):
    required = {"pool_id", "candidate_record_id", "longitude", "latitude", "is_active_final"}
    pools = {}
    seen = set()
    for row in read_rows(path, required):
        pool_id = row["pool_id"]
        if not pool_id.strip() or pool_id in seen:
            raise ValueError(f"Blank or duplicate pool ID: {pool_id!r}.")
        seen.add(pool_id)
        flag = row["is_active_final"]
        if flag not in ("True", "False"):
            raise ValueError(f"Invalid is_active_final value for {pool_id}.")
        if flag == "True":
            point = (float(row["longitude"]), float(row["latitude"]))
            if rrh_points.get(row["candidate_record_id"]) != point:
                raise ValueError(f"Invalid candidate ID or coordinates for active pool {pool_id}.")
            pools[pool_id] = point
    if not pools:
        raise ValueError("The final layout contains no active pools.")
    return pools


def calculate_feasible_links(rrh_points, pools):
    feasible = {}
    for rrh_id, rrh_point in rrh_points.items():
        options = {}
        for pool_id, pool_point in pools.items():
            distance = distance_km(rrh_point, pool_point)
            rtt = round_trip_delay_us(distance)
            if fits_link_limits(distance, rtt):
                options[pool_id] = Connection(pool_id, distance, rtt)
        if not options:
            raise ValueError(f"RRH {rrh_id} has no feasible pool.")
        feasible[rrh_id] = options
    return feasible


def require_matching_measurements(row, link):
    distance = float(row["distance_km"])
    rtt = float(row["round_trip_delay_us"])
    if (
        not (distance >= 0 and rtt >= 0 and fits_link_limits(distance, rtt))
        or not isclose(distance, link.distance_km, rel_tol=1e-12, abs_tol=1e-10)
        or not isclose(rtt, link.round_trip_delay_us, rel_tol=1e-12, abs_tol=1e-10)
    ):
        raise ValueError(f"Inconsistent link measurements for {row['record_id']} / {link.pool_id}.")


def validate_saved_links(path, feasible):
    required = {"stage", "record_id", "pool_id", "distance_km", "round_trip_delay_us", "category"}
    saved = set()
    for row in read_rows(path, required):
        if row["stage"] != "final":
            continue
        rrh_id, pool_id = row["record_id"], row["pool_id"]
        key = (rrh_id, pool_id)
        link = feasible.get(rrh_id, {}).get(pool_id)
        if key in saved or link is None:
            raise ValueError(f"Duplicate or infeasible final link: {key!r}.")
        if row["category"] not in POOL_CATEGORIES:
            raise ValueError(f"Invalid feasible link category for {key!r}.")
        require_matching_measurements(row, link)
        saved.add(key)
    missing = {(rrh_id, pool_id) for rrh_id, options in feasible.items() for pool_id in options} - saved
    if missing:
        raise ValueError(f"Missing final feasible link: {min(missing)!r}.")


def read_nearest_assignments(path, feasible):
    required = {
        "stage", "record_id", "status", "pool_id", "distance_km", "round_trip_delay_us",
        "nearest_distance_km", "feasible_pool_count", "feasible_pool_ids",
    }
    assignments = {}
    for row in read_rows(path, required):
        if row["stage"] != "final":
            continue
        rrh_id = row["record_id"]
        options = feasible.get(rrh_id, {})
        chosen = options.get(row["pool_id"])
        if rrh_id in assignments or chosen is None or row["status"] != "served":
            raise ValueError(f"Duplicate, unknown, or unserved final assignment for {rrh_id!r}.")
        listed_pools = row["feasible_pool_ids"].split(";")
        if len(listed_pools) != len(options) or set(listed_pools) != options.keys() or (
            int(row["feasible_pool_count"]) != len(options)
        ):
            raise ValueError(f"Inconsistent feasible pool list for {rrh_id}.")
        nearest_distance = min(link.distance_km for link in options.values())
        if chosen.distance_km != nearest_distance or not isclose(
            float(row["nearest_distance_km"]), nearest_distance, rel_tol=1e-12, abs_tol=1e-10
        ):
            raise ValueError(f"Invalid minimum-delay baseline for {rrh_id}.")
        require_matching_measurements(row, chosen)
        assignments[rrh_id] = chosen
    missing = feasible.keys() - assignments.keys()
    if missing:
        raise ValueError(f"Missing final assignment for {min(missing)}.")
    return assignments


def load_final_layout(directory: Path):
    rrh_points = {rrh.record_id: rrh.point for rrh in read_rrhs(directory / RRHS_FILE)}
    pools = read_active_pools(directory / POOLS_FILE, rrh_points)
    feasible = calculate_feasible_links(rrh_points, pools)
    validate_saved_links(directory / FEASIBLE_LINKS_FILE, feasible)
    nearest = read_nearest_assignments(directory / ASSIGNMENTS_FILE, feasible)
    return FixedLayout(
        tuple(sorted(pools)),
        {rrh_id: tuple(options.values()) for rrh_id, options in feasible.items()},
        nearest,
    )


def load_k35_layout(directory: Path):
    """Require the Phase 2 link rules and full coverage for the saved K=35 case."""
    if (MAX_LINK_DISTANCE_KM, MAX_ROUND_TRIP_DELAY_US) != (4.5, 200):
        raise ValueError("This comparison requires the original 4.5 km and 200 us link limits.")
    layout = load_final_layout(directory)
    actual = (
        len(layout.options_by_rrh), len(layout.pool_ids), sum(map(len, layout.options_by_rrh.values())),
    )
    expected = (1220, 35, 1984)
    if actual != expected:
        raise ValueError(f"Expected RRH, pool, and link totals {expected}. Found {actual}.")
    return layout


@dataclass(frozen=True)
class PoolSite:
    pool_id: str
    candidate_record_id: str
    point: tuple[float, float]


def saved_pool_sites(directory, layout):
    fields = {"pool_id", "candidate_record_id", "longitude", "latitude", "is_active_final"}
    sites = {
        row["pool_id"]: PoolSite(
            row["pool_id"], row["candidate_record_id"], (float(row["longitude"]), float(row["latitude"]))
        )
        for row in read_rows(directory / POOLS_FILE, fields) if row["is_active_final"] == "True"
    }
    return tuple(sites[pool] for pool in layout.pool_ids)


def make_pool_sites(rrhs):
    return tuple(PoolSite(pool_id(i), rrh.record_id, rrh.point) for i, rrh in enumerate(rrhs, 1))


def build_fixed_layout(rrhs, sites):
    pools = {site.pool_id: site.point for site in sites}
    rrh_points = {rrh.record_id: rrh.point for rrh in rrhs}
    if len(pools) != len(sites) or len(set(pools.values())) != len(sites):
        raise ValueError("Fixed layout contains duplicate pool IDs or coordinates.")
    if any(rrh_points.get(site.candidate_record_id) != site.point for site in sites):
        raise ValueError("Fixed layout contains sites outside the RRH candidate coordinates.")
    feasible = calculate_feasible_links(rrh_points, pools)
    options = {rrh_id: tuple(links.values()) for rrh_id, links in feasible.items()}
    nearest = {
        rrh_id: min(links, key=lambda link: (link.distance_km, link.pool_id))
        for rrh_id, links in options.items()
    }
    return FixedLayout(tuple(pools), options, nearest)


def farthest_first_sites(rrhs, k):
    candidates = candidate_indices(rrhs)
    if not 1 <= k <= len(candidates):
        raise ValueError(f"Requested {k} pools for {len(candidates)} available sites.")
    _, selected, _, _ = next(farthest_first(rrhs, candidates, {k}))
    return make_pool_sites(rrhs[index] for index in selected)


def minimum_cover_sites(rrhs, expected_k):
    """Minimize binary site selections with one coverage constraint per coordinate."""
    try:
        from scipy import __version__ as scipy_version
        from scipy.optimize import Bounds, LinearConstraint, milp
        from scipy.sparse import csc_matrix
    except ImportError as error:
        raise ValueError("The few-pool experiment requires SciPy from requirements-pool-scenarios.txt.") from error

    candidates = [rrhs[index] for index in sorted(candidate_indices(rrhs))]
    points = {rrh.record_id: rrh.point for rrh in candidates}
    size = len(points)
    column_index = {rrh_id: index for index, rrh_id in enumerate(points)}
    row_indices, column_indices = [], []
    coverage = calculate_feasible_links(points, points)
    for row, covered_by in enumerate(coverage.values()):
        row_indices.extend([row] * len(covered_by))
        column_indices.extend(column_index[pool] for pool in covered_by)
    matrix = csc_matrix(([1.0] * len(row_indices), (row_indices, column_indices)), shape=(size, size))
    options = {"mip_rel_gap": 0.0, "presolve": True}
    result = milp(
        [1.0] * size, integrality=1, bounds=Bounds(0, 1),
        constraints=LinearConstraint(matrix, 1, float("inf")), options=options,
    )
    if result.x is None:
        raise ValueError(f"Set cover returned no solution: {result.message}")
    selected = result.x.round()
    if any(abs(value - integer) > 1e-5 for value, integer in zip(result.x, selected)) or any(
        value not in (0, 1) for value in selected
    ) or min(matrix @ selected) < 1:
        raise ValueError("Set cover returned an invalid binary coverage solution.")
    sites = make_pool_sites(rrh for rrh, active in zip(candidates, selected) if active)
    if len(sites) != expected_k:
        raise ValueError(f"Expected K={expected_k}; solver returned {len(sites)} sites: {result.message}")

    bound = result.get("mip_dual_bound")
    gap = result.get("mip_gap")
    return sites, {
        "solver": "SciPy milp (HiGHS)", "scipy_version": scipy_version,
        "status": result.status, "message": result.message,
        "objective": len(sites), "solver_objective": result.fun,
        "lower_bound": float(bound) if bound is not None and isfinite(bound) else None,
        "relative_gap": float(gap) if gap is not None and isfinite(gap) else None,
        "optimality_certified": bool(result.status == 0 and bound is not None and isclose(bound, len(sites))),
        "settings": options, "candidate_sites": size, "coverage_constraints": size,
    }
