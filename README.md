# C-RAN fronthaul planner

This project reproduces a Barcelona metropolitan-area planning study from a saved station snapshot. It places baseband unit (BBU) pools, assigns remote radio heads (RRHs) to feasible pools, compares load balancing across three layouts, and evaluates the traffic multiplexing gain of fixed daily assignments. The project also includes a 5G NR link budget for an illustrative radio path at one station.

![Barcelona study area](scenario-map.png)

## Run the study

Use Python 3.12 or later. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
$plannerPython = '.\.venv\Scripts\python.exe'
& $plannerPython -m pip install -r requirements.txt
& $plannerPython planner.py
& $plannerPython -m unittest discover -s tests -v
```

On macOS or Linux, use `.venv/bin/python` as the environment's interpreter for the same commands. After dependency installation the workflow runs offline. It processes the saved [Infoantenas snapshot](dataset/stations_raw.csv), regenerates the minimum-delay searches, and produces the traffic and multiplexing reports. The test suite also runs independently from a clean checkout.

The default output is `runs/barcelona/`. Use `python planner.py --output-dir PATH` for another destination.

| Output inside the run directory | Contents |
| --- | --- |
| `dataset/stations_for_simulation.csv` | Classified real stations, synthetic RRHs, and traffic profile assignments |
| `results/min_delay_from_30/` and `results/min_delay_from_40/` | Candidate sites, feasible links, assignments, search history, workbook, and maps |
| `results/traffic_planning/` | Hourly traffic, count and traffic balancing, layout comparisons, and the load-balancing report |
| `results/multiplexing/` | Network and per-pool gain, fixed optimized assignments, move log, and charts |

## Inputs and methods

- [planning_config.yaml](planning_config.yaml) controls the study area, random seed, synthetic sites, traffic mix, and link model. The saved study uses 1,590 raw records and retains 1,020 classified real RRHs. It adds 200 synthetic RRHs, giving **1,220 RRHs at 819 distinct candidate coordinates**.
- [traffic_profiles.yaml](traffic_profiles.yaml) supplies hourly demand for the load-balancing and multiplexing studies. Its three 24-hour profiles use digitized LTE traffic shapes and the documented CNMC calibration. Values are megabytes per hour per RRH. The existing mix contains 249 residential, 379 office, and 592 mixed RRHs. The curves model Barcelona-area demand from the [published Task 3 inputs](https://github.com/MRTRauf/5GPLAN---ASG-1/tree/6c2369a/task3/phase3).
- [barcelona_20_pool_sites.txt](traffic_planning/barcelona_20_pool_sites.txt) fixes the published 20 candidates and their pool order. The 35-pool layout reuses the final minimum-delay pool sites. The 50-pool layout takes the first 50 sites of the same deterministic farthest-first sequence.
- Each RRH is assigned to one feasible pool. A link must be at most **4.5 km** and have modeled propagation RTT **strictly below 200 ?s**. RTT is twice the great-circle distance divided by the configured propagation speed. At 300 million m/s, the 4.5 km bound corresponds to 30 ?s.
- Minimum delay selects the nearest feasible pool. Both balancing methods place single-option RRHs first. Count balancing minimizes the current pool count and traffic balancing minimizes the projected hourly load. Both use a deterministic greedy order. The adopted traffic mapping stays fixed across the 24-hour comparison.

## Study results

| Result | Value |
| --- | --- |
| Minimum-delay placement | **35 pools** cover all 1,220 RRHs. At 34 pools, one RRH is unserved. |
| Candidate-site cover | **20 pools** cover all 1,220 RRHs in the published layout. |
| Load-balancing coverage | **100%** for every method at 20, 35, and 50 pools |
| Modeled peak and adoption hour | **15:00**, at **29,793,728 MB/h** of existing-mix demand |
| 5G NR link budget | **17.14 dB downlink**, **1.14 dB uplink** margin under the workbook assumptions |
| Multiplexing gain | **1.05608?** at all three pool counts, equivalent to **5.31%** less modeled capacity than dedicated per-RRH peaks |

At K=35, traffic load balancing changes 431 assignments and reduces the busiest pool at peak from 6,137,262 to 3,236,927 MB/h. [Load-balancing report](results/traffic_planning/load_report/engineering_summary.md)

Multiplexing gain is the sum of individual RRH peaks divided by the sum of the fixed-mapping pool peaks. The optimizer starts from the adopted traffic mapping, accepts feasible single-RRH moves that reduce the sum of pool peaks, and preserves the original busiest-pool cap. Each final capacity sum equals the simultaneous network peak of 29,793,728 MB/h. This lower bound certifies the gain for the modeled inputs and constraints. [Network and per-pool results](results/multiplexing/)

## Run individual stages

- `python process_stations.py`, `python select_bbu_pools.py`, and `python plot_bbu_results.py` run station processing, minimum-delay placement, and plotting. Selection and plotting accept `--results-dir`.
- `python -m traffic_planning`, `python -m traffic_planning.count_balancing`, `python -m traffic_planning.traffic_balancing`, `python -m traffic_planning.pool_scenarios`, and `python -m traffic_planning.load_report` generate the traffic stages in order under `results/traffic_planning/`. Use the same traffic config across stages and see the notes for [traffic balancing](traffic_planning/traffic_balancing.md) and [layout scenarios](traffic_planning/pool_scenarios.md).
- `python -m traffic_planning.multiplexing --output PATH` runs the multiplexing study using the saved minimum-delay baseline, calibrated profiles, and published sites.
- `python extract_infoantenas.py` requests live station records. Use the committed snapshot for the benchmark above.

The RF workbook evaluates an assumed 300 m radio path for site proxy `CATR0019A`. Propagation and equipment assumptions determine the reported margins. Fronthaul distances are geographic approximations. Fibre routes, equipment delays, spare capacity, and operational failover require deployment-specific data. Processing-card sizing requires a validated workload conversion and usable capacity per card. [Radio link budget workbook and assumptions](radio_link_budget/README.md)
