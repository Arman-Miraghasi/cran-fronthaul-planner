# Independent verification of C-RAN fronthaul planning

## Verdict

The saved numerical results passed independent reconstruction. All 15 requested traffic, assignment, and reporting checks were verified. The broader assignment's processing-card provisioning requirement remains partial because it needs a validated demand-to-compute conversion and a card capacity model. The audit found and corrected two report reproducibility defects. The reference experiment's numerical results were reproduced byte for byte after those corrections. See the [requirement compliance matrix](requirement_compliance.csv) and [verification summary](verification_summary.json).

Requirements were reviewed from the Phase 2 engineering report (`5GPLAN phase2.pdf`) and the two-page load balancing brief (`Project review_phase2_RRH_balancing_and_load_balancing.pdf`). These course PDFs are local reference material under `task_references/`. Thesis-style charts were checked against the written descriptions in the brief. The original thesis figures were unavailable for direct graphical comparison.

## Frozen baseline and independent methods

The frozen dataset contains 1,220 distinct RRH IDs and 819 candidate coordinates. The baseline has 35 active pools, 1,984 feasible links, and 100% modeled coverage. Its mean and maximum assigned distances are 2.193393 km and 4.368221 km. Its maximum propagation RTT is 29.121475 microseconds. Both Phase 2 search starts returned the same final layout. The tracked Phase 2 sources, configuration, datasets, and output trees match Git HEAD `88ef905`.

The independent verifier uses three-dimensional unit-sphere chords for great-circle distances, a separate RTT conversion, Decimal accumulation for the greedy traffic replay, and direct formulas for distribution metrics. It compared 131,760 Stage 5 assignment rows with explicit replays and checked the Stage 3 and Stage 4 exports. It rebuilt graph membership, enforced the inclusive 4.5 km and exclusive 200 microsecond thresholds, detected duplicate keys, checked mandatory assignments, and verified the use of one fixed graph per layout. The greedy rules use no pool capacity guard. Zero-demand and equal-load fixtures were exercised in the automated suite.

Pool distributions include every active pool, including zero-load pools. Standard deviations are population values. A zero-mean traffic distribution has coefficient of variation 0 and Jain index 1 by convention. The distance P95 is the nearest-rank percentile on selected links. Pairwise moves use stable RRH identifiers. The [numerical evidence](independent_numerical_results.json) includes count and traffic fairness, actual assigned-link statistics, reassignment, and graph resilience indicators.

The historical Phase 2 report describes choosing removal trials by the fewest exclusive RRHs. The current CLI evaluates nested farthest-first prefixes and drops the last site during a downward search. Both saved searches resolve to the verified 35-pool layout. The README describes the current prefix rule. The report appendix also names several supplements as spreadsheets. The saved exports use CSV for those tables and XLSX for the pool workbook.

## Traffic, fairness, and trade-offs

The audit reconstructed the three 24-hour profiles for every RRH. The existing mix peaks at 17:00 at 448,880 MBph. The designated reference remains 15:00. The 17:00 adopted map reproduces all 24 hourly pool loads without changes to assignments. The homogeneous cases use their individual residential or office series. Total network demand is conserved across maps, with zero observed residual for the frozen inputs.

At K=35, count balancing reduces the highest pool count from 249 to 131, moves 414 RRHs (33.93%), and raises RRH-count Jain fairness from 0.3632 to 0.5293. Mean assigned distance rises from 2.193 to 2.633 km. The 131 RRHs that depend exclusively on BBU_25 remain assigned there.

| Layout | Minimum-delay traffic Jain | Count-balanced traffic Jain | Traffic-balanced traffic Jain | Single-option RRHs |
| --- | ---: | ---: | ---: | ---: |
| K=20 | 0.4547 | 0.4778 | 0.4779 | 881 |
| K=35 | 0.3597 | 0.5281 | 0.5277 | 511 |
| K=50 | 0.4226 | 0.6488 | 0.6470 | 112 |

For fixed total demand and pool count, a lower sum of squared pool loads gives a higher Jain index. The traffic algorithm minimizes projected load at each step under a particular RRH order and commits each placement immediately. The independent replay reproduced the small Jain disadvantages at K=35 and K=50. It also found individual feasible moves after the traffic pass that would reduce the squared-load sum by 11,700,250 and 9,970,500 MBph squared in the two layouts. These counterfactual moves demonstrate the effect of local decisions.

## Layouts and independent covering certificate

The active sites for K=35 match Phase 2 exactly. K=50 matches an independently replayed farthest-first prefix. All three layouts cover 1,220 RRHs. The K=20 layout changes both count and placement. Comparisons involving this layout therefore combine both effects. Counts of mandatory connections and alternates describe modeled outage exposure under one pool failure. Physical resilience additionally depends on correlated failure modes, alternative route availability, reserve capacity, and failover behavior.

For K=20, the selected 20 candidate sites independently provide full coverage. The saved binary HiGHS run reported status 0, primal and dual objective 20 within numerical tolerance, and zero reported gap. A separate linear program used a conservatively enlarged spherical incidence matrix and computed nonnegative demand-site weights. The [certificate](site_cover_dual_certificate.csv) stores integer numerators with denominator 100,000,000. The largest weight any candidate covers is 99,999,999 and the total weight is 1,942,129,576. Thus any 19 sites can cover at most 1,900,000,000 units of weight. This verifies the lower bound independently of the original binary solver status. A feasible cover with 20 sites attains it. The certificate concerns site count on these candidate coordinates and link assumptions. Both balancing assignments remain greedy.

## Figures and corrected defects

All 25 rendered 300 DPI PNGs were visually reviewed. An isolated rerender checked actual Matplotlib bar heights and line values against audited tables, pool ID order, legends, method colors, hour markers, units, and equivalent axis scales. The 25 PNGs, seven CSV tables, manifest, and engineering summary matched the published report byte for byte. Each of the nine histograms contains 1,220 selected links. The figures disclose synthetic demand and use MBph instead of processing capacity. See [figure verification](figure_verification.json).

1. **Configured reference hour omitted from Stage 5A.** The report required the designated reference in the snapshot grid, while the grid only included instructor hours, peak, and adoption. A valid 12:00 reference with 17:00 adoption reached the report without a 12:00 snapshot. The all-hours scenario exporter now includes the designated reference for all three demand cases. A regression test covers the alternate reference and an isolated end-to-end run produced the 12:00 plots while retaining 17:00 adoption.
2. **Obsolete baseline chart survived regeneration.** Report publishing replaced current filenames and left earlier hour-specific scenario figures outside the manifest. The publisher now removes only obsolete files in its 24-hour baseline scenario filename family after successful generation. A seeded stale-chart regression test and an isolated run verified removal. Other output families retain their existing paths.

With the default configuration, the regenerated assignments, fairness, coverage, and traffic outputs matched by checksum. The repository English-language audit found no Indonesian technical text in the scanned source, configuration, tests, documentation, or saved text exports. Dataset identifiers retain their original spelling.

## Test execution and reproducibility

The complete Windows virtual-environment suite passed 50 tests with zero failures, including 15 original Phase 2 tests. Both original saved-result audits passed, with 70,345 and 50,382 checks respectively. A clean Phase 2 run processed the saved raw CSV, regenerated both searches and plots, and passed both audits again. The processed CSV and all result CSVs and PNGs matched byte for byte. Workbooks were checked semantically, including the named sheets and feasible edge lists. Clean Phase 3 reruns matched all 58 earlier files, in addition to the 34 final report files. Solver and graph results were reproduced with Python 3.14.2, SciPy 1.18.1, and Matplotlib 3.11.2. Use the recorded versions and candidate ordering when reproducing a specific optimal placement across environments.

Run these commands from the repository root in PowerShell. The Stage 5 audit dependency file includes the base requirements and SciPy. The input snapshots come from the saved raw or processed dataset. The commands require no live extraction.

On a clean checkout, first run the four Phase 3 numerical stages and report generation in the [README workflow](../../../README.md#reproduce-and-verify). The detailed numerical and figure evidence linked above and the two Phase 2 audit JSON files are local outputs generated by the commands below. The release includes this audit, the compliance matrix, the verification summary, and the site-cover certificate.

```powershell
$plannerPython = '.\.venv\Scripts\python.exe'
& $plannerPython -m pip install -r requirements-pool-scenarios.txt
& $plannerPython -B -m unittest discover -s tests -v
& $plannerPython -B tests/validate_phase_results.py --results-dir results/min_delay_from_30 --report results/phase3/verification/phase2_from_30.json
& $plannerPython -B tests/validate_phase_results.py --results-dir results/min_delay_from_40 --report results/phase3/verification/phase2_from_40.json
& $plannerPython -B -m phase3.verification
& $plannerPython -B -m phase3.verification_figures
```

To reproduce Phase 2 in a temporary directory and preserve the saved baseline files:

```powershell
$auditWork = Join-Path $env:TEMP ('cran-reproduction-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $auditWork | Out-Null
$stations = Join-Path $auditWork 'stations.csv'
& $plannerPython -B process_stations.py --output $stations
foreach ($k in 30, 40) {
    $layout = Join-Path $auditWork "min_delay_from_$k"
    $report = Join-Path $auditWork "phase2_from_$k.json"
    & $plannerPython -B select_bbu_pools.py $stations --candidate-pools $k --results-dir $layout
    & $plannerPython -B plot_bbu_results.py --results-dir $layout
    & $plannerPython -B tests/validate_phase_results.py --results-dir $layout --report $report
}
```

For isolated Phase 3 reproduction, pass temporary output directories to `export_traffic_model`, `export_count_balancing`, `export_traffic_balancing`, and `export_pool_scenarios`. The [suite](../../../tests/test_phase3_pool_scenarios.py) exercises independent output directories and identical repeat exports. The figure verifier regenerates its complete bundle in a temporary directory and compares SHA-256 hashes to the published report.
