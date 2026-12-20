"""Verify Task 6 against the independently checked Task 5 layouts and demand."""

from collections import defaultdict
from decimal import Decimal
from statistics import mean

from settings import RRHS_FILE

from .verification import HOURS, METHODS, check_fields, indexed, read_json, require, rows


def verify_multiplexing(results):
    experiment = results / "phase3" / "pool_scenarios"
    manifest = read_json(experiment / "manifest.json")
    adoption = manifest["adoption"]["hour"]
    profiles = manifest["inputs"]["traffic_config"]["profiles"]
    baseline_dir = results / manifest["inputs"]["baseline_directory"]
    rrh_profiles = {row["record_id"]: row["traffic_profile"] for row in rows(baseline_dir / RRHS_FILE)}
    curves = {rrh: tuple(Decimal(str(value)) for value in profiles[profile])
              for rrh, profile in rrh_profiles.items()}
    dedicated = sum(map(max, curves.values()))
    simultaneous = [sum(hour_loads) for hour_loads in zip(*curves.values())]
    target = results / "task6"
    network = indexed(rows(target / "network.csv"), "k", "method")
    pool_rows = indexed(rows(target / "pools.csv"), "k", "method", "pool")
    assignments = indexed(rows(target / "mg_assignments.csv"), "k", "record_id")
    moves = defaultdict(list)
    for row in rows(target / "moves.csv"):
        moves[row["k"]].append(row)

    checked_moves = 0
    for case in manifest["layouts"].values():
        k = str(case["k"])
        source = experiment / case["directory"]
        pools = [row["pool_id"] for row in rows(source / "active_pools.csv")]
        graph = indexed(rows(source / "feasible_links.csv"), "record_id", "pool_id")
        mappings = {method: {} for method in METHODS}
        for row in rows(source / "rrh_assignments.csv"):
            if row["traffic_scenario"] == "existing_mix" and row["hour"] == adoption:
                rrh = row["record_id"]
                mappings[row["method"]][rrh] = row["pool_id"]
        baseline = mappings["traffic_balanced"]
        optimized = {rrh: assignments.pop((k, rrh)) for rrh in baseline}
        for rrh, row in optimized.items():
            require(row["tb_pool"] == baseline[rrh] and row["profile"] == rrh_profiles[rrh]
                    and (rrh, row["mg_pool"]) in graph,
                    f"Task 6 assignment does not use a feasible Task 5 link for {rrh}.")
            link = graph[rrh, row["mg_pool"]]
            check_fields(row, {"km": link["distance_km"], "rtt_us": link["round_trip_delay_us"]}, rrh)

        def daily(mapping):
            members = {pool: [] for pool in pools}
            for rrh, pool in mapping.items():
                members[pool].append(curves[rrh])
            return members, {
                pool: [sum(traffic) for traffic in zip(*members[pool])] for pool in pools
            }

        replay = baseline.copy()
        _, loads = daily(replay)
        cap = max(map(max, loads.values()))
        pooled = sum(map(max, loads.values()))
        for step, row in enumerate(moves.pop(k, ()), 1):
            rrh, source_pool, destination = row["record_id"], row["source"], row["destination"]
            require(int(row["step"]) == step and replay[rrh] == source_pool and row["profile"] == rrh_profiles[rrh] and
                    (rrh, destination) in graph and source_pool != destination,
                    f"Invalid Task 6 move for K={k}, step {step}.")
            replay[rrh] = destination
            members, loads = daily(replay)
            require(all(members.values()) and max(map(max, loads.values())) <= cap,
                    f"Task 6 move emptied a pool or exceeded the original peak cap at K={k}.")
            updated = sum(map(max, loads.values()))
            require(updated < pooled, f"Task 6 move did not reduce provisioned load at K={k}.")
            check_fields(row, {"reduction_mbph": pooled - updated}, "Move log")
            pooled = updated
            checked_moves += 1
        require(replay == {rrh: row["mg_pool"] for rrh, row in optimized.items()}, "Task 6 move replay differs.")

        for label, mapping in zip(("MD", "CB", "TB", "MG"), (*mappings.values(), replay)):
            members, loads = daily(mapping)
            require([sum(values) for values in zip(*loads.values())] == simultaneous,
                    f"Fixed-day traffic is incomplete for K={k}, {label}.")
            total = sum(map(max, loads.values()))
            require(max(simultaneous) <= total <= dedicated, f"Invalid capacity bounds for K={k}, {label}.")
            for pool, load in loads.items():
                peak = max(load)
                pool_dedicated = sum(map(max, members[pool]))
                record = pool_rows.pop((k, label, pool))
                require(record["peak_hour"] == HOURS[load.index(peak)], f"Wrong peak hour for {pool}.")
                check_fields(record, {"rrhs": len(members[pool]), "dedicated_mbph": pool_dedicated,
                                      "pooled_mbph": peak, "gain": pool_dedicated / peak if peak else 1}, pool)
            links = [graph[rrh, pool] for rrh, pool in mapping.items()]
            distances = [float(link["distance_km"]) for link in links]
            check_fields(network.pop((k, label)), {
                "dedicated_mbph": dedicated, "pooled_mbph": total, "gap_mbph": total - max(simultaneous),
                "gain": dedicated / total if total else 1,
                "saving_pct": 100 * (1 - total / dedicated) if dedicated else 0,
                "busiest_mbph": max(map(max, loads.values())),
                "mean_km": mean(distances), "max_km": max(distances),
                "max_rtt_us": max(float(link["round_trip_delay_us"]) for link in links),
                "changed_vs_tb": sum(pool != baseline[rrh] for rrh, pool in mapping.items()),
            }, f"K={k}, {label}")
    require(not any((network, pool_rows, assignments, moves)), "Task 6 contains unexpected rows.")
    return {"network_cases": len(manifest["layouts"]) * 4, "moves_replayed": checked_moves}
