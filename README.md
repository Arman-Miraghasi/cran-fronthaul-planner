# C-RAN Fronthaul Planning and BBU Pool Placement

This project assigns remote radio heads (RRHs) to baseband unit (BBU) pools in the Barcelona metropolitan area. Phase 2 evaluates minimum-delay assignments on a nested farthest-first placement sequence. Phase 3 compares minimum delay, RRH-count balancing, and traffic-load balancing on three fixed layouts. The saved Phase 2 baseline covers all 1,220 RRHs with 35 pools and 1,984 feasible links.

![Study area in the Barcelona metropolitan area](scenario-map.png)

Study bounds are `(1.815856, 41.186855, 2.133773, 41.532925)` in west, south, east, north order. Station records come from Spain's [Infoantenas portal](https://geoportal.minetur.gob.es/VCTEL/vcne.do).

## Environment and Phase 2 workflow

From the repository root in Windows PowerShell, create a virtual environment and select its interpreter:

```powershell
python -m venv .venv
$plannerPython = '.\.venv\Scripts\python.exe'
& $plannerPython -m pip install -r requirements-pool-scenarios.txt
```

The audited environment uses Python 3.14.2, SciPy 1.18.1, and Matplotlib 3.11.2. The base dependencies in `requirements.txt` are sufficient for Phase 2 and Phase 3 Stages 2-4. The full dependency file adds SciPy for the K=20 site-cover solver and the independent covering certificate. Use the audited versions for byte-level comparison of the generated report and to reproduce a specific solver-selected placement.

For the audited configuration, use a Windows checkout with Git `core.autocrlf=true` for the historical Phase 2 inputs. Select Python 3.14.2 before creating the environment and install the recorded numerical, rendering, and data packages:

```powershell
& $plannerPython -m pip install -r requirements-pool-scenarios.txt 'numpy==2.5.5' 'scipy==1.18.1' 'matplotlib==3.11.2' 'Pillow==13.0.0' 'PyYAML==6.0.4' 'openpyxl==3.1.5'
```

The release workflow below starts from the saved Barcelona snapshot and runs offline after dependencies are installed. The live Infoantenas extractor requires network access. Its output can differ as portal records change. The base dependencies provide Matplotlib figures, PyYAML configuration, and openpyxl workbook support.

| Script | Purpose | Output |
| --- | --- | --- |
| `extract_infoantenas.py` | Retrieves stations and available assigned frequency bands within the study bounds. | `dataset/stations_raw.csv` |
| `process_stations.py` | Cleans and deduplicates records, classifies real 4G/5G stations, adds synthetic RRHs, and assigns traffic profiles. | `dataset/stations_for_simulation.csv` |
| `select_bbu_pools.py` | Searches consecutive K values and assigns RRHs to their closest feasible active pools. | Six CSV files and `bbu_pool_rrhs.xlsx` in the selected results directory. |
| `plot_bbu_results.py` | Generates scenario, assignment, distance, coverage, and connectivity plots. | Ten PNGs in the results directory's `figures/` folder. |

## Configuration

Edit [config.yaml](config.yaml); `settings.py` loads and validates its settings. Restart a script after changing YAML. The following excerpt reflects the current configuration; retain the other settings in the actual file:

```yaml
scenario:
  study_bounds: [1.815856, 41.186855, 2.133773, 41.532925]
  synthetic_rrhs: 200
  seed: 42

min_delay:
  max_round_trip_delay_us: 200
  propagation_speed_m_per_s: 300000000
  max_link_distance_km: 4.5
  candidate_pool_count: 30

traffic_profiles:
  mode: random
  random_percentages:
    residential: 20
    office: 30
    mixed: 50
  geographic_zones: []

paths:
  results_dir: results
  min_delay_subdir: min_delay_from_30
  figures_dir: figures
```

- `synthetic_rrhs` controls how many additional RRHs are uniformly sampled within the study bounds. Set it to zero to use only real records. Synthetic RRHs also participate in pool selection.
- `seed` makes synthetic positions and random traffic assignment reproducible for the same input and settings.
- `candidate_pool_count` is the starting K, not the final count. A starting value above the number of distinct candidate coordinates is capped at the available sites.
- `min_delay_subdir` names the output folder beneath `results_dir`. Changing K does not automatically rename this folder; change it too, or use `--results-dir`, to preserve separate runs.
- Other YAML sections configure extraction requests, frequency proxies, Earth radius, output filenames, and figure appearance.

Dataset and results directories resolve relative to the project directory unless absolute. The figure directory resolves relative to the selected results directory unless absolute. Explicit relative command-line paths resolve relative to the working directory. Use plain filenames for CSV and image filename settings. In Windows YAML paths, use forward slashes or single-quoted strings containing backslashes.

Rerun extraction and downstream steps after changing study bounds. Rerun processing and downstream steps after changing synthetic RRHs, seed, traffic settings, or technology classification. Rerun selection and plotting after changing starting K or link limits.

### Traffic profiles

Every real and synthetic RRH receives a `residential`, `office`, or `mixed` profile.

- In `random` mode, percentages must sum to 100. They are sampling probabilities, so observed shares can differ slightly.
- In `geographic` mode, add zones containing `profile` and `bounds: [west, south, east, north]`. The first matching zone applies; RRHs outside all zones are labelled `mixed`. No geographic zones are currently configured.

Assignment maps distinguish traffic profiles by RRH colour and assigned pools by link colour. Unserved RRHs have red crosses.

## Consecutive-K search

Candidate sites use distinct RRH coordinates, preferring real records at shared real/synthetic coordinates. Farthest-first placement creates a deterministic sequence: the K-pool layout uses the first K sites, and K+1 adds the next site. This nesting ensures that adding pools cannot worsen nearest-pool distances or coverage.

The program first evaluates `candidate_pool_count`:

1. If any RRH is unserved, increase K by one until all RRHs are served.
2. If all RRHs are served, decrease K by one until the first failure, then select the preceding feasible K. Stop at K=1 if it remains feasible.

If the minimum feasible K is 31, a start at 25 tests `25, 26, ..., 31`. A start at 34 tests `34, 33, 32, 31, 30` and selects 31. **Every tested K, including the failed boundary value, is saved in `k_search.csv` and plotted in `distance_vs_k.png`.**

This finds the minimum K within the nested placement sequence. It does not prove a global minimum across other pool locations or combinations of sites.

### Link limits

A feasible link has distance **at most** `max_link_distance_km` and RTT **strictly below** `max_round_trip_delay_us`:

```text
round_trip_delay_us = 2 * distance_km * 1,000,000,000 / propagation_speed_m_per_s
```

Each RRH chooses the closest feasible active pool, which also gives the lowest propagation delay at the configured constant speed. An RRH with no feasible pool is unserved.

At 300,000,000 m/s, the strict 200 microsecond threshold permits distances strictly below 30 km. The additional configured 4.5 km limit is tighter and corresponds to 30 microseconds of RTT.

## Outputs

The current configuration saves minimum-delay outputs under `results/min_delay_from_30/`.

| File | Contents |
| --- | --- |
| `scenario_rrhs.csv` | RRH IDs, coordinates, synthetic flags, and traffic profiles. |
| `bbu_pools.csv` | Pool IDs, candidate RRH IDs, coordinates, and initial/final activity flags. |
| `nearest_pool_assignments.csv` | Per-stage RRH status, optimal pool, distance, RTT, and feasible pool IDs/count. |
| `k_comparison.csv` | Initial, expanded when applicable, and final stage summaries: K, coverage, distance statistics, served RTT, and link limits. |
| `feasible_links.csv` | Every feasible RRH-to-pool link and its category at each reported stage. |
| `k_search.csv` | Every tested K in search order, active pool IDs, feasibility (`accepted`), coverage, and distance statistics. |
| `bbu_pool_rrhs.xlsx` | Summary category counts and per-pool categorized RRH lists. |

`k_comparison.csv` contains stage snapshots; use `k_search.csv` for the full tested sequence. The `expanded` stage appears only when K increases above its starting value.

### Excel workbook

The workbook contains **tables only**:

- **Read me:** category definitions and units.
- **Summary:** three category counts and total feasible RRHs per active pool and reported stage.
- **BBU_XX:** that pool's RRH lists, including stage, category, traffic profile, coordinates, distance, RTT, optimal pool, and alternative pool IDs. Filter `Stage` to `final` for the selected layout.

Categories are recalculated for each stage:

1. **Only feasible pool:** the RRH has no other feasible connection.
2. **Optimal pool with alternatives:** this pool is the closest choice, and other feasible pools exist.
3. **Feasible but not optimal:** this pool is a backup; another pool is the closest choice.

### Figures

The `figures/` subdirectory contains:

| Filename | Plot |
| --- | --- |
| `scenario_without_pools.png` | RRH locations before assignment, distinguishing real and synthetic records. |
| `min_delay_assignments_initial.png`, `min_delay_assignments_final.png` | Initial/final assignments, traffic profiles, and unserved RRHs. |
| `distance_vs_k.png` | Maximum, 95th-percentile, and mean distance for every tested K, with the effective link limit and chosen K. |
| `distance_distribution.png` | CDF of nearest-active-pool distances for the reported stages, including unserved RRHs. |
| `min_delay_coverage.png` | Served/unserved counts and coverage percentages. |
| `min_delay_pool_categories_initial.png`, `min_delay_pool_categories_final.png` | Three category counts per pool. |
| `min_delay_rrh_options_initial.png`, `min_delay_rrh_options_final.png` | Feasible pool count per RRH. |

Category PNGs remain part of the figure output. Maps use independently scaled longitude and latitude axes when `plot.map_aspect` is `auto`.

## Saved scenario and results

The saved dataset contains **1,590 raw records**, **1,020 classified real RRHs**, and **200 synthetic RRHs**: **1,220 RRHs at 819 distinct candidate coordinates**. Real classifications comprise 307 4G, 93 5G, and 620 supporting both. These labels are frequency-based estimates marked `frequency_inferred`.

| Saved run | Tested K values | Selected K | Final coverage |
| --- | --- | ---: | ---: |
| `results/min_delay_from_30/` | 30, 31, 32, 33, 34, 35 | 35 | 1,220/1,220 |
| `results/min_delay_from_40/` | 40, 39, 38, 37, 36, 35, 34 | 35 | 1,220/1,220 |

At K=34, one RRH remains unserved. At K=35, maximum nearest-pool distance is **4.368 km**, the 95th percentile is **3.622 km**, mean distance is **2.193 km**, and maximum served RTT is **29.121 microseconds**. Live extraction can change as the portal's records change.

![RRH scenario before BBU assignment](results/min_delay_from_30/figures/scenario_without_pools.png)

See the [final assignment map](results/min_delay_from_30/figures/min_delay_assignments_final.png), [distance-versus-K chart](results/min_delay_from_30/figures/distance_vs_k.png), and [Excel workbook](results/min_delay_from_30/bbu_pool_rrhs.xlsx).

## Command-line overrides

To regenerate a Phase 2 run starting at 40 pools in temporary storage:

```powershell
$phase2Scratch = Join-Path $env:TEMP ('cran-phase2-' + [guid]::NewGuid())
& $plannerPython -B select_bbu_pools.py --candidate-pools 40 --results-dir $phase2Scratch
& $plannerPython -B plot_bbu_results.py --results-dir $phase2Scratch
```

Use the same results directory for selection and plotting. Processing accepts a positional raw CSV, `--output`, `--synthetic`, and `--seed`. Selection accepts a positional processed CSV. Plotting accepts `--figures-dir`. A custom processing input writes the configured processed filename beside that input unless `--output` is supplied.

## Phase 3 model and assignments

Phase 3 uses the frozen Phase 2 RRH population and the three sets of 24 hourly values in [phase3.yaml](phase3.yaml). Each profile is specified independently in megabytes per hour per RRH, abbreviated MBph. The existing mix comprises 249 residential, 379 office, and 592 mixed RRHs. The all-residential and all-office experiments apply the respective profile to every RRH. All curves are synthetic and configurable. The default existing-mix demand peaks at **17:00 at 448,880 MBph**. The instructor's designated reference is **15:00**.

Let `F(r)` be the feasible pools for RRH `r`. Every RRH is assigned to exactly one pool in `F(r)`. The limits are distance at most **4.5 km** and propagation RTT strictly below **200 microseconds**. The model allows unlimited pool processing capacity.

| Method | Deterministic assignment rule |
| --- | --- |
| Minimum delay | Choose the pool in `F(r)` with the smallest modeled RTT, equivalent to the shortest distance at the configured constant propagation speed. Break a tie by pool ID. |
| RRH-count balancing | Place all single-option RRHs first. Process the remaining RRHs in ascending order of `len(F(r))`, breaking ties by RRH ID. For each RRH, minimize the current pool count `N(p)` over `F(r)` and immediately increment the selected count. |
| Traffic-load balancing | Place all single-option RRHs first and accumulate their demand into the initial pool load. At hour `h`, order the remaining RRHs by ascending `len(F(r))`, descending demand `d(r,h)`, then RRH ID. Select the pool that minimizes `L(p,h) + d(r,h)` over `F(r)` and update its load immediately. |

Both balancing methods break pool-selection ties by shorter feasible distance, then pool ID. These are greedy heuristics with local decisions. The theoretical hourly assignments measure how the chosen pools would change with demand. The default adoption policy uses the modeled existing-mix peak, then evaluates the adopted mapping with all 24 hourly demands. `reference_hour` and `traffic_balancing.adoption_policy` are distinct settings. An approved override can adopt the designated reference hour.

### Experimental layouts and metrics

| Layout | Placement | Coverage |
| --- | --- | ---: |
| Few, K=20 | Minimum set cover over the 819 frozen candidate coordinates. | 1,220/1,220 |
| Normal, K=35 | Saved final Phase 2 sites, pool IDs, and feasible links. | 1,220/1,220 |
| Many, K=50 | Fixed first 50 sites of the deterministic farthest-first sequence. | 1,220/1,220 |

For K=20, the binary objective minimizes the sum of selected sites, subject to at least one feasible selected site for every RRH coordinate. SciPy's HiGHS solver returned matching primal and dual objectives of 20 within numerical tolerance. The independent audit also verified a fractional packing certificate with a lower bound above 19, and independently checked full coverage with the selected 20 sites. Both checks apply to this candidate set and link model.

At K=35, count balancing reduced the largest pool count from 249 to 131, reassigned 414 RRHs (33.93%), and raised the RRH-count Jain index from 0.3632 to 0.5293. Mean assigned distance increased from 2.193 to 2.633 km. At the 17:00 peak, count balancing slightly exceeded traffic-load balancing on the traffic Jain index at K=35 and K=50. The [cross-layout table](results/phase3/final_report/tables/cross_layout_comparison.csv) records both fairness indices, load concentration, coverage, reassignment, mean and maximum RTT, and mean, maximum, and 95th-percentile assigned distance for each method. The Jain index for pool values `x` is `sum(x)^2 / (K * sum(x^2))`. Population standard deviation and coefficient of variation use all active pools. The zero-load convention is Jain 1 and coefficient of variation 0. Distance P95 uses nearest rank.

### Source and result structure

| Source under `phase3/` | Results under `results/phase3/` | Release scope |
| --- | --- | --- |
| `traffic.py`, `reporting.py`, and `__main__.py` | `traffic_model/` - profiles, network demand, and scenario curves. | Regenerated locally. |
| `assignment.py`, `layouts.py`, `metrics.py`, and `count_balancing.py` | `count_balancing_k35/` - feasible count balancing, pool counts, and comparison metrics. | Regenerated locally. |
| `traffic_balancing.py` | `traffic_balancing_k35/` - hourly snapshots, fixed adopted mapping, per-pool traffic, and sensitivity cases. | Regenerated locally. |
| `pool_scenarios.py` | `pool_scenarios/` - placement and assignment experiments, feasible graphs, and input and solver manifest. | Regenerated locally. |
| `final_report.py` and `final_report_data.py` | `final_report/` - [engineering summary](results/phase3/final_report/engineering_summary.md), 25 figures, seven tables, and a reporting manifest. | Committed academic deliverables. |
| `verification.py` and `verification_figures.py` | `verification/` - [engineering audit](results/phase3/verification/engineering_audit.md), [requirement compliance](results/phase3/verification/requirement_compliance.csv), [verification summary](results/phase3/verification/verification_summary.json), and [site-cover certificate](results/phase3/verification/site_cover_dual_certificate.csv). | Four committed audit artifacts. Detailed numerical, figure, and Phase 2 audit JSON files can be regenerated locally. |

## Reproduce and verify

From a clean checkout, run the commands below from the repository root with the interpreter selected above. Run the four Phase 3 numerical stages before report generation and testing. Their local outputs supply the report, independent verifier, and regression fixtures. The numerical stages start from the committed Phase 2 baseline and the Phase 3 configuration. The Phase 2 validation commands write audit JSON to a separate temporary directory.

```powershell
$phase2AuditDir = Join-Path $env:TEMP ('cran-phase2-audits-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $phase2AuditDir | Out-Null
& $plannerPython -B tests/validate_phase_results.py --results-dir results/min_delay_from_30 --report (Join-Path $phase2AuditDir 'from_30.json')
& $plannerPython -B tests/validate_phase_results.py --results-dir results/min_delay_from_40 --report (Join-Path $phase2AuditDir 'from_40.json')
& $plannerPython -B -m phase3
& $plannerPython -B -m phase3.count_balancing
& $plannerPython -B -m phase3.traffic_balancing
& $plannerPython -B -m phase3.pool_scenarios
& $plannerPython -B -m phase3.final_report
& $plannerPython -B -m phase3.verification
& $plannerPython -B -m phase3.verification_figures
& $plannerPython -B -m unittest discover -s tests -v
```

The independent numerical verifier reconstructs the feasible graphs, assignments, metrics, and K=20 lower bound. The independent figure verifier checks plotted values and compares a temporary report with the published bundle. The [engineering audit](results/phase3/verification/engineering_audit.md) documents the isolated replays and how to regenerate detailed evidence. Course PDFs in `task_references/`, virtual environments, caches, and release preparation files are local material.

## Engineering limitations and academic follow-up

- The synthetic curves are illustrative. Calibrating Barcelona traffic requires approved demand measurements or a documented source model.
- Processing-card provisioning is partially addressed. The report presents traffic demand in MBph. Complete card estimates require an approved workload conversion and effective card capacity model.
- The K=20 certificate covers the specified 819 candidates and feasibility rules. Other physical deployment sites require separate analysis. K=20 changes placement as well as pool count, so comparisons involving that scenario combine both effects.
- Great-circle distance and propagation RTT approximate fronthaul links. Deployment assessment requires actual fibre routes and equipment delay. Alternative feasible links indicate potential connectivity after a pool loss. Operational resilience also depends on route diversity, failover, and resources at the surviving pools.

## Task 5 — Load balancing

Use these commands in a separate clean checkout with the pool scenario dependencies installed. They regenerate results under `results/phase3/`, including the tracked example report. The default `phase3.yaml` remains the 17:00 example.

```sh
python -m phase3 --config task5.yaml
python -m phase3.count_balancing
python -m phase3.traffic_balancing --config task5.yaml
python -m phase3.pool_scenarios --config task5.yaml --few-sites task5_k20.txt
python -m phase3.final_report
```

The Task 5 inputs come from [the Task 3 report data](https://github.com/MRTRauf/5GPLAN---ASG-1/tree/6c2369a/task3/phase3). We use the calibrated hourly profiles in `traffic_model/metadata.json` and the candidate IDs in `pool_scenarios/few_k20/active_pools.csv` in pool order. Several sets of 20 sites can cover the same area. Keeping the original sites makes the comparison repeatable. Without `--few-sites`, the solver selects a cover as before.

Check `results/phase3/final_report/tables/cross_layout_comparison.csv`. The peak is 15:00 with 29,793,728 MB/h. All nine cases serve 1,220 RRHs. For 35 pools, traffic balancing changes 431 assignments relative to minimum delay.

## Task 6 — Multiplexing gain

Run from the repository root with the same dependencies as Task 5.

```sh
python -m phase3.multiplexing
python -m unittest discover -s tests -p 'test_multiplexing.py'
```

This command reads the saved Phase 2 population, `task5.yaml` and `task5_k20.txt`. It rebuilds all three layouts and the MD, CB and TB assignments in memory. It does not overwrite Task 5. Use `--output PATH` for another destination.

[Task 6 results](results/task6/) include network and pool summaries, the final MG mapping, a move log and two plots. All loads are MB/h in the CSV files. Each assignment stays fixed for 24 hours. Following Monteiro (2016), equations 3.20–3.21, the network gain divides the sum of individual peaks by the sum of pool peaks. The gap is the latter sum minus the simultaneous network peak.

MG is our local search starting from TB. Each step selects the feasible single move with the largest positive reduction in the sum of pool peaks. Ties prefer a shorter distance change, then descending record and destination IDs. Each pool stays active and the largest pool peak cannot exceed its original TB value. The search stops when no single move improves the result. A zero gap certifies the best possible network gain for these inputs. Other inputs may leave a positive gap.
