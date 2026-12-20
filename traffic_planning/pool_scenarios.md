# Pool layout scenarios

Install the experiment dependencies with `python -m pip install -r requirements.txt`, then run `python -m traffic_planning.pool_scenarios`. The command reads `results/min_delay_from_30/` and `traffic_profiles.yaml`. Use `--config` to select another traffic profile configuration. It writes numerical results under `results/traffic_planning/pool_scenarios/`. The default reuses the published 20 sites in pool order. Pass `--solve-few` to select an optimal cover using SciPy.

## Layouts and coverage

With --solve-few, FEW solves the binary set-cover problem over the original candidate coordinates. Each variable indicates whether a site is opened. The objective is the sum of the binary variables. For each unique RRH coordinate, the sum of selected sites linked to it must be at least one. Co-located RRHs share a coverage constraint, and their assignments remain separate. The solver runs with presolve and zero relative gap tolerance. The experiment checks the rounded binary solution, then rebuilds and validates the full RRH graph. With SciPy 1.18.1, HiGHS returned status 0 with objective and bound both 20 within numerical tolerance. This certifies the minimum number of sites for the candidate set and link model. [SciPy MILP documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)

NORMAL uses the saved final Phase 2 sites, IDs, edges, and minimum-delay mapping. MANY takes the first 50 sites of the deterministic Phase 2 farthest-first sequence and recomputes the graph. Each of the three methods uses its layout's graph. New layouts use fresh pool identifiers in the order emitted by the placement method, so join sites across layouts by candidate record ID or coordinate. The traffic and count methods use their existing greedy rules.

## Published results

The calibrated existing-mix demand peaks at 15:00 at 29,793,728 MBph. All nine layout and assignment combinations cover 1,220 RRHs. The 20-pool layout changes placement as well as pool count. The comparison table gives fairness, reassignment, peak load, distance and latency for each case. [Cross-layout comparison](../results/traffic_planning/load_report/tables/cross_layout_comparison.csv)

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
