# Task 4 — 5G NR link budget (review draft)

The editable workbook is [`5G_NR_Link_Budget.xlsx`](5G_NR_Link_Budget.xlsx). It contains four sheets: the calculated downlink/uplink budget, the connection to the Barcelona project scenario, a readable formula guide, and sources/limitations.

The example selects Infoantenas record `CATR0019A` from the Phase 3 dataset at `(2.127939 E, 41.387238 N)`. Its assigned 3600–3700 MHz range motivates a 3.65 GHz n78 example. The record is labelled 4G+5G by frequency inference; it does **not** establish that an NR carrier is active at that site. In the normal 35-pool layout, this RRH proxy is assigned to `BBU_11` at a modelled 2.749937 km fronthaul distance. That fronthaul distance is separate from the assumed 300 m radio distance to a hypothetical outdoor UE.

The earlier project data contain no UE coordinates or actual gNB equipment specification. The workbook therefore labels the 300 m UE offset, transmit power, antenna gain, feeder loss, noise figure, SINR target and interference allowance as design assumptions where appropriate. The numerical pass result is an illustrative calculation, not a measured coverage claim.

For team review, please check the RF design assumptions against the instructor's expectation for “real values”, especially gNB power, antenna gain, receiver noise figure, target SINR and user distance. The workbook formulas and cached results have been checked for errors; the two margin cross-checks evaluate to zero.

Scenario provenance: [Phase 3 code commit](https://github.com/Arman-Miraghasi/cran-fronthaul-planner/tree/53ea00b5e95585ddc5ba37e7ecd149eca0f03362). This is a review branch; the workbook has not been submitted to Atenea.
