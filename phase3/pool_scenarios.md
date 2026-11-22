# Stage 5A pool scenarios

Install the experiment dependencies with `python -m pip install -r requirements-pool-scenarios.txt`, then run `python -m phase3.pool_scenarios`. The command reads `results/min_delay_from_30/` and `phase3.yaml`. Use `--config` to select another Phase 3 traffic YAML. It writes numerical results under `results/phase3/pool_scenarios/`. Use the same SciPy version as the manifest to reproduce a specific solver-selected layout when multiple optimal covers exist.

## Layouts and coverage

FEW solves the binary set-cover problem over the original candidate coordinates. Each variable indicates whether a site is opened. The objective is the sum of the binary variables. For each unique RRH coordinate, the sum of selected sites linked to it must be at least one. Co-located RRHs share a coverage constraint, and their assignments remain separate. The solver runs with presolve and zero relative gap tolerance. The experiment checks the rounded binary solution, then rebuilds and validates the full RRH graph. With SciPy 1.18.1, HiGHS returned status 0 with objective and bound both 20 within numerical tolerance. This certifies the minimum number of sites for the candidate set and link model. [SciPy MILP documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)

NORMAL uses the saved final Phase 2 sites, IDs, edges, and minimum-delay mapping. MANY takes the first 50 sites of the deterministic Phase 2 farthest-first sequence and recomputes the graph. Each of the three methods uses its layout's graph. New layouts use fresh pool identifiers in the order emitted by the placement method, so join sites across layouts by candidate record ID or coordinate. The traffic and count methods use their existing greedy rules.

## Results for the supplied synthetic curves

Coverage was 100% for all nine layout and assignment combinations. At the adopted existing-mix peak of 17:00, the network carried 448,880 MBph under every mapping. The designated reference hour was 15:00. Each cell with three values follows the order **minimum delay / RRH-count balancing / traffic-load balancing**.

| Layout | Traffic Jain index | RRH-count Jain index | Maximum pool load (MBph) | Mean assigned distance (km) | Reassigned RRHs |
| --- | --- | --- | --- | --- | --- |
| FEW | 0.4547 / 0.4778 / 0.4779 | 0.4587 / 0.4795 / 0.4795 | 108,175 / 88,625 / 87,625 | 2.741 / 2.862 / 2.913 | 0 / 126 / 168 |
| NORMAL | 0.3597 / 0.5281 / 0.5277 | 0.3632 / 0.5293 / 0.5290 | 92,650 / 48,945 / 48,945 | 2.193 / 2.633 / 2.664 | 0 / 414 / 435 |
| MANY | 0.4226 / 0.6488 / 0.6470 | 0.4242 / 0.6490 / 0.6483 | 51,370 / 23,365 / 23,685 | 1.663 / 2.841 / 2.953 | 0 / 711 / 783 |

At peak, both balancing methods raised traffic fairness and lowered the maximum load relative to minimum delay. Count balancing achieved slightly higher traffic Jain values than traffic balancing in NORMAL and MANY. Traffic balancing increased mean distance and RTT across all layouts, with mean RTTs of 19.42, 17.76 and 19.69 μs for FEW, NORMAL and MANY. Under the fixed FEW traffic-balanced mapping, BBU_01 reached 89,250 MBph at 15:00. The highest pool load at the 17:00 network peak was 87,625 MBph.

FEW changes both the number and the locations of pools, so differences involving it combine count and placement effects. The modeled numbers of RRHs with alternate pools are 339, 709 and 1,108 for FEW, NORMAL and MANY. Their respective worst single-pool failures remove all feasible paths for 190, 131 and 24 RRHs. These figures describe coverage options under the link model. Operational resilience depends on route independence, failover and available infrastructure.

## Tables and manifest

`cross_scenario_comparison.csv` joins the per-layout `scenario_summary.csv` files. Its row key is `(layout, k, traffic_scenario, hour, method)`. Each per-layout folder also contains:

| Output | Key and contents |
| --- | --- |
| `active_pools.csv` | `pool_id`, candidate record, coordinates and mandatory RRHs. |
| `feasible_links.csv` | `(record_id, pool_id)`, with distance in km and propagation RTT in µs. |
| `feasible_option_distribution.csv` | Number of feasible pools and number of RRHs with that many options. |
| `rrh_assignments.csv` | `(traffic_scenario, hour, method, record_id)` with chosen and baseline pools, link measurements and demand. |
| `pool_snapshot_loads.csv` | `(traffic_scenario, hour, method, pool_id)` with RRH count and load in MBph. |
| `adopted_assignments.csv` | Existing-mix traffic mapping selected for physical adoption. |
| `fixed_hourly_pool_loads.csv` and `daily_pool_load_summary.csv` | Per-pool loads for all 24 hours on the fixed mappings and per-pool daily statistics. |
| `hourly_reassignment_counts.csv` and `hourly_reassignment_details.csv` | Pairwise existing-mix theoretical changes, with summaries and per-RRH records. |
| `scenario_summary.csv` | Coverage and resilience indicators, count and traffic metrics, selected-link metrics and conservation residual. Daily method aggregates appear on the existing-mix adoption-hour rows. |

All three demand scenarios use the same analysis hours. Population standard deviations include every active pool. Distance percentiles use nearest rank on the selected links. Daily mean traffic Jain is the arithmetic mean of the 24 hourly indices for the fixed mapping. The manifest records input and configuration hashes, candidate and pool IDs, the selected hours, and solver settings and status.
