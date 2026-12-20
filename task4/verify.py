"""Recompute the illustrative Task 4 margins from the workbook inputs."""

import csv
from math import hypot, isclose, log10
from pathlib import Path

from openpyxl import load_workbook

from settings import ASSIGNMENTS_FILE, PROCESSED_STATIONS_FILE, PROJECT_DIR


def verify_link_budget(baseline, *, processed=PROCESSED_STATIONS_FILE,
                       path=PROJECT_DIR / "task4" / "5G_NR_Link_Budget.xlsx"):
    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        budget = workbook["5G link budget"]
        context = workbook["Project context"]
        (frequency, bandwidth, distance, bs_height, ue_height, environment_height,
         bs_power, ue_power, bs_gain, ue_gain, bs_loss, ue_loss, bs_nf, ue_nf,
         sinr, interference, shadow, penetration, body, temperature, boltzmann, speed) = (
            budget[f"B{row}"].value for row in range(11, 33)
        )
        height = bs_height - ue_height
        distance_3d = hypot(distance, height)
        breakpoint = 4 * (bs_height - environment_height) * (ue_height - environment_height) * frequency * 1e9 / speed
        frequency_term = 20 * log10(frequency)
        if distance <= breakpoint:
            los = 32.4 + 21 * log10(distance_3d) + frequency_term
        else:
            los = 32.4 + 40 * log10(distance_3d) + frequency_term - 19 * log10(hypot(breakpoint, height))
        nlos = 35.3 * log10(distance_3d) + 22.4 + 21.3 * log10(frequency) - 0.3 * (ue_height - 1.5)
        path_loss = max(los, nlos)
        thermal_noise = 10 * log10(boltzmann * temperature * bandwidth * 1e6) + 30
        shared_margin = (bs_gain + ue_gain - bs_loss - ue_loss - path_loss - thermal_noise
                         - sinr - interference - shadow - penetration - body)
        downlink = bs_power + shared_margin - ue_nf
        uplink = ue_power + shared_margin - bs_nf
        limiting = "Uplink" if uplink < downlink else "Downlink"
        outcome = "PASS" if min(downlink, uplink) >= 0 else "FAIL"
        for cell, value in {"B4": downlink, "B5": uplink, "B42": path_loss, "B54": thermal_noise,
                            "B66": 0, "C66": 0}.items():
            if not isclose(budget[cell].value, value, abs_tol=1e-8):
                raise ValueError(f"Task 4 workbook calculation disagrees at {cell}.")
        if (budget["B6"].value, budget["B7"].value) != (limiting, outcome):
            raise ValueError("Task 4 workbook limiting direction or outcome disagrees.")
        site_id, operator = context["B8"].value, context["B9"].value
        with processed.open(encoding="utf-8-sig", newline="") as handle:
            site = next((row for row in csv.DictReader(handle) if
                         row["site_id"] == site_id and row["operator"] == operator), None)
        if site is None or "3600.00 - 3700.00" not in site["frequency_bands_mhz"]:
            raise ValueError("Task 4 site proxy or assigned band differs from the station snapshot.")
        with (baseline / ASSIGNMENTS_FILE).open(encoding="utf-8-sig", newline="") as handle:
            assignment = next((row for row in csv.DictReader(handle) if
                               row["record_id"] == site["record_id"] and row["stage"] == "final"), None)
        if (assignment is None or assignment["pool_id"] != context["B14"].value
                or not isclose(float(assignment["distance_km"]), float(context["B15"].value.split()[0]), abs_tol=5e-7)
                or not isclose(float(assignment["round_trip_delay_us"]), float(context["B16"].value.split()[0]), abs_tol=5e-7)):
            raise ValueError("Task 4 site proxy and the regenerated Phase 2 mapping disagree.")
        return {"site_id": site_id, "limiting_direction": limiting, "outcome": outcome,
                "downlink_margin_db": downlink, "uplink_margin_db": uplink}
    finally:
        workbook.close()
