# C-RAN fronthaul planner

This project reproduces a Barcelona metropolitan-area planning study from a saved station snapshot. It places baseband unit (BBU) pools, assigns remote radio heads (RRHs) to feasible pools, compares load balancing across three layouts, and evaluates the traffic multiplexing gain of fixed daily assignments. Task 4 adds an illustrative 5G NR radio link budget for one station in the same scenario.

![Barcelona study area](scenario-map.png)

## Run and verify the study

Use Python 3.12 or later. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
$plannerPython = '.\.venv\Scripts\python.exe'
& $plannerPython -m pip install -r requirements.txt
& $plannerPython planner.py
& $plannerPython -m unittest discover -s tests -v
```

On macOS or Linux, use `.venv/bin/python` as the environment's interpreter for the same commands. After dependency installation the workflow runs offline. It processes the saved [Infoantenas snapshot](dataset/stations_raw.csv), regenerates the minimum-delay searches, produces the traffic and multiplexing reports, and audits the results. The test suite also runs independently from a clean checkout.

The default output is `runs/barcelona/`. Use `python planner.py --output-dir PATH` for another destination. The workflow writes its verification summary to `results/phase3/verification/verification_summary.json` inside that directory after all checks pass.

| Output inside the run directory | Contents |
| --- | --- |
| `dataset/stations_for_simulation.csv` | Classified real stations, synthetic RRHs, and traffic profile assignments |
| `results/min_delay_from_30/` and `results/min_delay_from_40/` | Candidate sites, feasible links, assignments, search history, workbook, and maps |
| `results/phase3/` | Hourly traffic, count and traffic balancing, layout comparisons, engineering report, and audit evidence |
| `results/task6/` | Network and per-pool gain, fixed optimized assignments, move log, and charts |

## Inputs and methods

- [config.yaml](config.yaml) controls the study area, random seed, synthetic sites, traffic mix, and link model. The saved study uses 1,590 raw records and retains 1,020 classified real RRHs. It adds 200 synthetic RRHs, giving **1,220 RRHs at 819 distinct candidate coordinates**.
- [phase3.yaml](phase3.yaml) is the common traffic configuration for Phase 3 and Tasks 5 and 6, replacing the duplicate Task 5 configuration. Its three 24-hour profiles use digitized LTE traffic shapes and the documented CNMC calibration. Values are megabytes per hour per RRH. The existing mix contains 249 residential, 379 office, and 592 mixed RRHs. The curves model Barcelona-area demand from the [published Task 3 inputs](https://github.com/MRTRauf/5GPLAN---ASG-1/tree/6c2369a/task3/phase3).
- [task5_k20.txt](task5_k20.txt) fixes the published 20 candidates and their pool order. The 35-pool layout reuses Phase 2's final pool sites. The 50-pool layout takes the first 50 sites of the same deterministic farthest-first sequence.
- Each RRH is assigned to one feasible pool. A link must be at most **4.5 km** and have modeled propagation RTT **strictly below 200 ?s**. RTT is twice the great-circle distance divided by the configured propagation speed. At 300 million m/s, the 4.5 km bound corresponds to 30 ?s.
- Minimum delay selects the nearest feasible pool. Both balancing methods place single-option RRHs first. Count balancing minimizes the current pool count and traffic balancing minimizes the projected hourly load. Both use a deterministic greedy order. The adopted traffic mapping stays fixed across the 24-hour comparison.

## Verified results

| Result | Verified value |
| --- | --- |
| Phase 2 nested placement | **35 pools** cover all 1,220 RRHs. At 34 pools, one RRH is unserved. |
| Candidate-site cover | **20 pools** suffice. An independent fractional packing certificate proves a lower bound of 20 for the same candidates and link rules. |
| Load-balancing coverage | **100%** for every method at 20, 35, and 50 pools |
| Modeled peak and adoption hour | **15:00**, at **29,793,728 MB/h** of existing-mix demand |
| Task 4 link budget | **17.14 dB downlink**, **1.14 dB uplink** margin under the workbook assumptions |
| Task 6 multiplexing | **1.05608?** at all three pool counts, equivalent to **5.31%** less modeled capacity than dedicated per-RRH peaks |

The audit independently checked **98,820** layout-assignment rows and reproduced **24** report figures. It also checked both Phase 2 workbooks, all **12** Task 6 network cases, and all **9** optimization moves. At K=35, traffic load balancing changes 431 assignments and reduces the busiest pool at peak from 6,137,262 to 3,236,927 MB/h. [Engineering report](results/phase3/final_report/engineering_summary.md) ? [Verification summary](results/phase3/verification/verification_summary.json)

Task 6 defines gain as the sum of individual RRH peaks divided by the sum of the fixed-mapping pool peaks. The optimizer starts from the adopted traffic mapping, accepts feasible single-RRH moves that reduce the sum of pool peaks, and preserves the original busiest-pool cap. Each final capacity sum equals the simultaneous network peak of 29,793,728 MB/h. This lower bound certifies the gain for the modeled inputs and constraints. [Network and per-pool results](results/task6/)

## Run individual stages

- `python process_stations.py`, `python select_bbu_pools.py`, and `python plot_bbu_results.py` run the individual Phase 2 steps. Selection and plotting accept `--results-dir`. Use `python verify_min_delay.py --help` for the standalone Phase 2 verifier.
- `python -m phase3`, `python -m phase3.count_balancing`, `python -m phase3.traffic_balancing`, `python -m phase3.pool_scenarios`, and `python -m phase3.final_report` generate the traffic stages in order under `results/phase3/`. Use the same traffic config across stages and see the notes for [traffic balancing](phase3/traffic_balancing.md) and [layout scenarios](phase3/pool_scenarios.md).
- `python -m phase3.multiplexing --output PATH` runs Task 6 using the saved Phase 2 baseline, calibrated profiles, and published sites.
- `python extract_infoantenas.py` requests live station records. Use the committed snapshot for the benchmark above.

The RF workbook evaluates an assumed 300 m radio path for site proxy `CATR0019A`. Propagation and equipment assumptions determine the reported margins. Fronthaul distances are geographic approximations. Fibre routes, equipment delays, spare capacity, and operational failover require deployment-specific data. Processing-card sizing requires a validated workload conversion and usable capacity per card. [Task 4 workbook and assumptions](task4/README.md)
