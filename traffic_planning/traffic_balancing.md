# Traffic-load balancing

Run `python -m traffic_planning.traffic_balancing` to compare assignments on the final 35-pool layout in `results/min_delay_from_30/`. The runner validates the saved links against Phase 2 geometry and uses the same active pools and feasible edges for all three methods. The `--config` option accepts an alternative traffic YAML file.

The traffic heuristic assigns every single-option RRH first. It orders the other RRHs by ascending feasible option count, descending hourly demand, and ascending `record_id`. For each RRH it picks the feasible pool with the lowest projected load, breaking ties by shortest distance and then ascending `pool_id`. RTT is checked when constructing the feasible graph and grows with distance at the configured propagation speed. Load is updated immediately after each decision. This deterministic greedy procedure makes local choices and has no guarantee of a global optimum. Pool processing capacity is unlimited.

The experiment independently balances 08:00, 15:00, 21:00, and the modeled peak of the existing RRH profile mix, using the earliest hour to break peak ties. `traffic_balancing.adoption_policy` defaults to `modeled_peak`. Set `designated_reference`, which adopts the configured designated hour and adds it to the analysis if necessary. The `reference_hour` section still controls traffic model reporting. The experiment evaluates the adopted mapping for 24 hours with the same pool for each RRH throughout. The homogeneous cases use this same comparison hour and run the traffic algorithm with uniform residential or office demand. Their delay and count mappings match the existing-mix baselines.

## Output schemas

Files are written under `results/traffic_planning/traffic_balancing_k35/`. Hours are `HH:00` and pool and RRH references use the Phase 2 IDs. Columns ending in `_mbph` are in MB per hour.

| File | Row key and fields |
| --- | --- |
| `hourly_traffic_assignments.csv` | `hour, record_id` for the independently balanced existing-mix snapshots. Each assignment includes `pool_id`, `rrh_demand_mbph`, `distance_km`, `round_trip_delay_us`, `feasible_pool_count`, `is_forced`, and `baseline_pool_id`. |
| `adopted_traffic_assignments.csv` | `adoption_hour, record_id` with the same assignment fields. This is the fixed physical mapping for the existing mix. |
| `homogeneous_traffic_assignments.csv` | `scenario, hour, record_id` with the same assignment fields, independently calculated for each homogeneous scenario at adoption time. |
| `mandatory_pool_loads.csv` | `scenario, hour, pool_id`, plus `forced_rrhs` and `initial_load_mbph` before flexible assignments. `is_forced` in the assignment CSVs identifies the individual mandatory RRHs. |
| `fixed_adopted_hourly_loads.csv` | `hour, pool_id`, plus `load_mbph` evaluated under the adopted mapping and its constant `rrh_count`. Covers 24 hours. |
| `pool_traffic_comparison.csv` | `scenario, hour, method, pool_id`, plus `load_mbph` and `rrh_count`. Includes the existing mix at each analysis hour and both homogeneous cases at adoption. |
| `traffic_balancing_summary.csv` | `scenario, hour, method`, plus coverage, count and traffic distributions, separate count and traffic Jain indices, reassignment vs. minimum delay, selected-link distance and RTT, and total traffic conservation fields. |
| `hourly_reassignment_counts.csv` | `from_hour, to_hour`, plus `includes_adopted_hour`, `changed_rrhs`, `changed_percent`, and `unchanged_rrhs`, calculated on the independent existing-mix assignments. |
| `hourly_reassignment_details.csv` | `from_hour, to_hour, record_id`, plus `from_pool_id`, `to_pool_id`, and `changed_pool`. Contains the identities of changed and stable RRHs for each pair. |
| `traffic_balancing_metadata.json` | Input hashes, curve provenance, link limits, reference and adoption policies, modeled peak, and calculation conventions. |
| `pool_traffic_comparison.png` and `traffic_fairness_comparison.png` | Per-pool loads at adoption and traffic fairness for each existing-mix analysis hour, respectively. |

Report dispersion across all active pools, including zero-load pools, using population standard deviation and coefficient of variation (standard deviation divided by mean). An all-zero load vector is assigned a traffic Jain index of 1 and a traffic coefficient of variation of 0. The 95th percentile uses nearest rank on assigned-link distance. The traffic conservation fields compare total assigned pool load against the sum of all RRH demand and record the residual in MBph. The default YAML documents the calibrated profiles used for load balancing and multiplexing.
