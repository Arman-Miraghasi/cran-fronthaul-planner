# Barcelona fronthaul verification

The unified workflow regenerated the Barcelona scenario from the committed snapshot on Windows with Python 3.12.8, SciPy 1.18.1, and Matplotlib 3.11.2. The regression suite passed 54 tests. The published reports use the calibrated Phase 3 profiles and the fixed 20-site layout from Task 5.

| Area | Verification |
| --- | --- |
| Minimum-delay placement | The runs starting at 30 and 40 both select 35 pools, covering 1,220 RRHs. At 34 pools, one RRH is unserved. All 12 committed Phase 2 CSV tables matched the generated tables. Both regenerated Excel workbooks passed their row, link and summary checks. |
| Candidate-site coverage | A separately reconstructed graph covers all 1,220 RRHs with the published 20 candidates. The fractional packing certificate proves a 20-site lower bound over the 819 candidate coordinates. |
| Load balancing | An independent geometry and assignment replay checked 98,820 rows across three layouts, three demand scenarios, three methods, and three analysis hours. The existing mix peaks at 29,793,728 MB/h at 15:00. |
| Reporting | The figure verifier checked plotted values and reproduced all 24 report figures byte for byte within the run. The report contains seven CSV tables. |
| Task 4 | Independent calculations matched the workbook's cached downlink and uplink margins of +17.14 dB and +1.14 dB. The station proxy, its assigned band, and the final fronthaul assignment matched the snapshot and regenerated Phase 2 results. |
| Task 6 | The verifier checked the Task 5 starting assignments, reconstructed all per-pool and network capacities across 12 cases, and replayed all nine moves. At K=20, 35, and 50 the optimized provisioned load equals the simultaneous network peak and yields a gain of 1.05608. |

Run the commands in the [project README](../../../README.md) to regenerate the two Phase 2 audit JSON files, the independent numerical and figure audit JSON files, the cover certificate, and the verification summary. Use the [reporting checklist](../final_report/tables/reporting_checklist.csv) and [requirement compliance table](requirement_compliance.csv) to locate the evidence for each assignment requirement.

Processing-card estimates need a validated workload conversion and usable capacity per card. The link budget uses illustrative radio equipment and path assumptions. The coverage and multiplexing conclusions apply to the study's candidate sites, feasibility rules and traffic profiles.
