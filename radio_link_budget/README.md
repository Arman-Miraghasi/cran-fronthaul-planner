# 5G NR radio link budget

The editable workbook is [`5G_NR_Link_Budget.xlsx`](5G_NR_Link_Budget.xlsx). It contains four sheets: the calculated downlink/uplink budget, the connection to the Barcelona project scenario, a readable formula guide, and sources/limitations.

The example selects Infoantenas record `CATR0019A` from the saved Barcelona station dataset at `(2.127939 E, 41.387238 N)`. Its assigned 3600–3700 MHz range motivates a 3.65 GHz n78 example. The record is labelled 4G+5G by frequency inference from its assigned bands. In the normal 35-pool layout, this RRH proxy is assigned to `BBU_11` at a modelled 2.749937 km fronthaul distance. That fronthaul distance is separate from the assumed 300 m radio distance to a hypothetical outdoor UE.

The earlier project data contain no UE coordinates or actual gNB equipment specification. The workbook therefore labels the 300 m UE offset, transmit power, antenna gain, feeder loss, noise figure, SINR target and interference allowance as design assumptions where appropriate. The illustrative example returns +17.14 dB downlink and +1.14 dB uplink margins.

[Original scenario commit](https://github.com/Arman-Miraghasi/cran-fronthaul-planner/tree/53ea00b5e95585ddc5ba37e7ecd149eca0f03362).
