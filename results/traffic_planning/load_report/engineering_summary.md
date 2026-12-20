# C-RAN fronthaul load balancing

## Experimental setup

The frozen Barcelona-area scenario contains 1,220 RRHs and 819 candidate coordinates. Each link has a maximum distance of 4.5 km and a propagation RTT strictly below 200 microseconds. Pool processing is unlimited in the assignment model.

Digitized LTE DL+UL traffic profiles from the 2016 Porto thesis, calibrated using CNMC Spain 2026T2 statistics.

The reference hour is 15:00. The existing-mix demand peaks at 15:00 (29,793,728 MBph). The traffic-balancing mapping is adopted at 15:00 and held fixed for 24 hours. The reassignment table compares separately computed theoretical mappings. Per-pool 24-hour means are the arithmetic means of the 24 hourly loads on fixed mappings.

## Assignment methods

Minimum delay selects the nearest feasible pool. RRH-count balancing assigns single-option RRHs first and then selects the feasible pool with the lowest current count. Traffic-load balancing uses the same forced assignments and chooses the feasible pool with the lowest projected load after prioritizing constrained and higher-demand RRHs. Both balancing methods are greedy and produce locally determined assignments.

## Comparative findings

Results use the existing mix and adopted mappings. Peak pool loads are evaluated at the modeled network peak. Jain indices closer to 1 indicate more equal pool loads or counts.

| Layout | Method | Traffic Jain at adoption | RRH-count Jain | Peak maximum (MBph) | Mean distance (km) | Mean RTT (microseconds) | Reassigned RRHs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Few pools (K=20) | Minimum delay | 0.4557 | 0.4587 | 7,136,113 | 2.741 | 18.27 | 0 |
| Few pools (K=20) | RRH-count balancing | 0.4775 | 0.4795 | 5,867,815 | 2.862 | 19.08 | 126 |
| Few pools (K=20) | Traffic-load balancing | 0.4776 | 0.4795 | 5,822,325 | 2.905 | 19.37 | 162 |
| Normal pools (K=35) | Minimum delay | 0.3605 | 0.3632 | 6,137,262 | 2.193 | 14.62 | 0 |
| Normal pools (K=35) | RRH-count balancing | 0.5285 | 0.5293 | 3,236,927 | 2.633 | 17.56 | 414 |
| Normal pools (K=35) | Traffic-load balancing | 0.5282 | 0.5290 | 3,236,927 | 2.660 | 17.73 | 431 |
| Many pools (K=50) | Minimum delay | 0.4228 | 0.4242 | 3,418,270 | 1.663 | 11.09 | 0 |
| Many pools (K=50) | RRH-count balancing | 0.6493 | 0.6490 | 1,560,397 | 2.841 | 18.94 | 711 |
| Many pools (K=50) | Traffic-load balancing | 0.6472 | 0.6482 | 1,571,257 | 2.957 | 19.71 | 796 |

| Layout | Modeled coverage (%) | Single-option RRHs | RRHs with alternatives (%) | Worst single-pool loss of feasibility (RRHs) |
| --- | ---: | ---: | ---: | ---: |
| Few pools (K=20) | 100.0 | 881 | 27.79 | 190 |
| Normal pools (K=35) | 100.0 | 511 | 58.11 | 131 |
| Many pools (K=50) | 100.0 | 112 | 90.82 | 24 |

- **Few pools (K=20).** Traffic-load balancing had the highest traffic Jain index at adoption. Traffic balancing changed the peak maximum from 7,136,113 to 5,822,325 MBph and mean distance from 2.741 to 2.905 km. Count balancing reassigned 126 RRHs and traffic balancing reassigned 162.
- **Normal pools (K=35).** RRH-count balancing had the highest traffic Jain index at adoption. Traffic balancing changed the peak maximum from 6,137,262 to 3,236,927 MBph and mean distance from 2.193 to 2.660 km. Count balancing reassigned 414 RRHs and traffic balancing reassigned 431.
- **Many pools (K=50).** RRH-count balancing had the highest traffic Jain index at adoption. Traffic balancing changed the peak maximum from 3,418,270 to 1,571,257 MBph and mean distance from 1.663 to 2.957 km. Count balancing reassigned 711 RRHs and traffic balancing reassigned 796.

## Interpretation and limitations

The 20-pool case uses a minimum candidate-site cover. The normal case reuses the final Phase 2 layout. The 50-pool case uses a fixed farthest-first prefix. Comparisons involving the 20-pool case combine site placement and pool count. Alternative links indicate modeled coverage options. Operational resilience also depends on route independence, spare processing resources, and failover.

MBph expresses hourly demand. Processing-card provisioning requires an approved conversion and equipment model. The daily network, assigned-distance, and mean-pool-load plots follow the assignment's written descriptions of thesis Figures 4.21, 4.3, and 4.4. See the requirement checklist for the mapping to assignment pages 1 and 2 and Stage 5B.

## Figures and tables

- [baseline/minimum_delay_0800.png](baseline/minimum_delay_0800.png) - Minimum-delay pool traffic at 08:00. Normal layout (K=35) | Existing profile mix.
- [baseline/minimum_delay_1500.png](baseline/minimum_delay_1500.png) - Minimum-delay pool traffic at 15:00. Normal layout (K=35) | Existing profile mix.
- [baseline/minimum_delay_2100.png](baseline/minimum_delay_2100.png) - Minimum-delay pool traffic at 21:00. Normal layout (K=35) | Existing profile mix.
- [baseline/scenario_loads_1500.png](baseline/scenario_loads_1500.png) - Minimum-delay traffic by demand scenario at 15:00. Normal layout (K=35) | Reference and modeled peak.
- [tables/baseline_pool_loads.csv](tables/baseline_pool_loads.csv) - Source values for the normal-layout minimum-delay figures.
- [baseline/rrh_traffic_profiles.png](baseline/rrh_traffic_profiles.png) - Hourly traffic profiles per RRH. Residential, office, and mixed demand.
- [baseline/network_daily_traffic.png](baseline/network_daily_traffic.png) - Total network traffic over 24 hours. Existing profile mix summed across all 1,220 RRHs.
- [balancing/rrh_counts_k20.png](balancing/rrh_counts_k20.png) - Assigned RRHs by pool and method. Few pools (K=20) | Existing profile mix | Adoption hour 15:00.
- [balancing/peak_pool_load_k20.png](balancing/peak_pool_load_k20.png) - Pool traffic at modeled peak 15:00. Few pools (K=20) | Fixed mappings, traffic adoption 15:00.
- [balancing/mean_daily_pool_load_k20.png](balancing/mean_daily_pool_load_k20.png) - Mean hourly pool traffic over 24 hours. Few pools (K=20) | Arithmetic mean under fixed mappings.
- [traffic_scenarios/balanced_sensitivity_k20.png](traffic_scenarios/balanced_sensitivity_k20.png) - Traffic-balanced pool loads at 15:00. Few pools (K=20) | Reference-hour assignments solved separately.
- [distance_analysis/assigned_distance_k20.png](distance_analysis/assigned_distance_k20.png) - Distribution of assigned fronthaul link lengths. Few pools (K=20) | Adoption hour 15:00 | 1,220 RRHs per method.
- [balancing/rrh_counts_k35.png](balancing/rrh_counts_k35.png) - Assigned RRHs by pool and method. Normal pools (K=35) | Existing profile mix | Adoption hour 15:00.
- [balancing/peak_pool_load_k35.png](balancing/peak_pool_load_k35.png) - Pool traffic at modeled peak 15:00. Normal pools (K=35) | Fixed mappings, traffic adoption 15:00.
- [balancing/mean_daily_pool_load_k35.png](balancing/mean_daily_pool_load_k35.png) - Mean hourly pool traffic over 24 hours. Normal pools (K=35) | Arithmetic mean under fixed mappings.
- [traffic_scenarios/balanced_sensitivity_k35.png](traffic_scenarios/balanced_sensitivity_k35.png) - Traffic-balanced pool loads at 15:00. Normal pools (K=35) | Reference-hour assignments solved separately.
- [distance_analysis/assigned_distance_k35.png](distance_analysis/assigned_distance_k35.png) - Distribution of assigned fronthaul link lengths. Normal pools (K=35) | Adoption hour 15:00 | 1,220 RRHs per method.
- [balancing/rrh_counts_k50.png](balancing/rrh_counts_k50.png) - Assigned RRHs by pool and method. Many pools (K=50) | Existing profile mix | Adoption hour 15:00.
- [balancing/peak_pool_load_k50.png](balancing/peak_pool_load_k50.png) - Pool traffic at modeled peak 15:00. Many pools (K=50) | Fixed mappings, traffic adoption 15:00.
- [balancing/mean_daily_pool_load_k50.png](balancing/mean_daily_pool_load_k50.png) - Mean hourly pool traffic over 24 hours. Many pools (K=50) | Arithmetic mean under fixed mappings.
- [traffic_scenarios/balanced_sensitivity_k50.png](traffic_scenarios/balanced_sensitivity_k50.png) - Traffic-balanced pool loads at 15:00. Many pools (K=50) | Reference-hour assignments solved separately.
- [distance_analysis/assigned_distance_k50.png](distance_analysis/assigned_distance_k50.png) - Distribution of assigned fronthaul link lengths. Many pools (K=50) | Adoption hour 15:00 | 1,220 RRHs per method.
- [tables/assigned_link_distance_histograms.csv](tables/assigned_link_distance_histograms.csv) - Assigned-link counts by distance interval.
- [tables/mean_hourly_pool_loads.csv](tables/mean_hourly_pool_loads.csv) - Arithmetic means of 24 hourly pool loads under fixed mappings.
- [tables/traffic_balancing_sensitivity.csv](tables/traffic_balancing_sensitivity.csv) - Independently balanced demand scenarios at the reference hour.
- [tables/cross_layout_comparison.csv](tables/cross_layout_comparison.csv) - All three methods on the adopted existing-mix mappings.
- [pool_comparison/fairness_and_load.png](pool_comparison/fairness_and_load.png) - Fairness and peak load by pool layout. Fixed traffic mapping from 15:00 | Peak load evaluated at 15:00.
- [pool_comparison/link_tradeoffs.png](pool_comparison/link_tradeoffs.png) - Assigned-link performance and reassignment. Fixed traffic mapping from 15:00 | Peak load evaluated at 15:00.
- [pool_comparison/coverage_and_alternatives.png](pool_comparison/coverage_and_alternatives.png) - Coverage and connection alternatives by pool layout. Fixed traffic mapping from 15:00 | Peak load evaluated at 15:00.
- [tables/hourly_assignment_changes.csv](tables/hourly_assignment_changes.csv) - Theoretical RRH changes and percentages between modeled hours. The adopted mapping is fixed for daily evaluation.
- [tables/reporting_checklist.csv](tables/reporting_checklist.csv) - Reporting requirements and associated artifacts.
