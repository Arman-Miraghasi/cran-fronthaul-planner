"""Load per-RRH profiles and evaluate hourly demand for three traffic scenarios."""

import csv
from dataclasses import dataclass
from math import fsum, isfinite
from pathlib import Path

import yaml

from select_bbu_pools import read_rrhs
from settings import TRAFFIC_PROFILE_TYPES

HOURS = range(24)
COMPARISON_HOURS = (8, 15, 21)
UNIT = "MBph"
SCENARIOS = {
    "existing_mix": None,
    "all_residential": "residential",
    "all_office": "office",
}


def hour_label(hour):
    return f"{hour:02d}:00"


@dataclass(frozen=True)
class TrafficModel:
    profiles: dict[str, tuple[float, ...]]
    curve_source: dict[str, str]
    reference_policy: str
    designated_hour: int
    adoption_policy: str = "modeled_peak"

    def rrh_demand(self, rrh, hour, scenario="existing_mix"):
        """Return the MBph for one RRH at the given hour in the given scenario."""
        if type(hour) is not int or hour not in HOURS:
            raise ValueError("Hour must be an integer from 0 to 23.")
        if rrh.traffic_profile not in self.profiles:
            raise ValueError(f"Invalid traffic profile for {rrh.record_id}.")
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown traffic scenario: {scenario!r}.")
        profile = SCENARIOS[scenario] or rrh.traffic_profile
        return self.profiles[profile][hour]

    def network_demands(self, rrhs):
        """Sum the individual RRH loads for every scenario and hour."""
        rrhs = tuple(rrhs)
        if not rrhs:
            raise ValueError("Network demand requires at least one RRH.")
        return {
            scenario: tuple(
                fsum(self.rrh_demand(rrh, hour, scenario) for rrh in rrhs)
                for hour in HOURS
            )
            for scenario in SCENARIOS
        }

    def reference_hour(self, modeled_peak_hour):
        if self.reference_policy == "modeled_peak":
            return modeled_peak_hour
        return self.designated_hour

    def adoption_hour(self, modeled_peak_hour):
        if self.adoption_policy == "designated_reference":
            return self.designated_hour
        return modeled_peak_hour


def load_traffic_model(path: Path):
    with path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    if not isinstance(config, dict) or config.get("unit") != UNIT:
        raise ValueError(f"Traffic configuration must be a mapping with unit {UNIT}.")

    definitions = config.get("profiles")
    if not isinstance(definitions, dict) or definitions.keys() != set(TRAFFIC_PROFILE_TYPES):
        raise ValueError("Profiles must contain exactly residential, office, and mixed.")
    profiles = {}
    for profile in TRAFFIC_PROFILE_TYPES:
        values = definitions[profile]
        if not isinstance(values, list) or len(values) != len(HOURS):
            raise ValueError(f"Profile {profile} must give exactly 24 hourly values.")
        for hour, value in enumerate(values):
            if type(value) not in (int, float) or not isfinite(value) or value < 0:
                raise ValueError(
                    f"Profile {profile} at {hour_label(hour)} must be finite and nonnegative."
                )
        profiles[profile] = tuple(values)

    source = config.get("curve_source")
    source_fields = ("status", "description", "scale")
    if not isinstance(source, dict) or any(
        not isinstance(source.get(key), str) or not source[key].strip()
        for key in source_fields
    ):
        raise ValueError("Curve source must document its status, description, and scale.")

    reference = config.get("reference_hour")
    if not isinstance(reference, dict) or reference.get("policy") not in ("designated", "modeled_peak"):
        raise ValueError("Reference hour policy must be designated or modeled_peak.")
    designated_hour = reference.get("designated_hour")
    if type(designated_hour) is not int or designated_hour not in HOURS:
        raise ValueError("Designated hour must be an integer from 0 to 23.")

    balancing = config.get("traffic_balancing", {})
    policy = balancing.get("adoption_policy", "modeled_peak") if isinstance(balancing, dict) else None
    if policy not in ("modeled_peak", "designated_reference"):
        raise ValueError("Adoption policy must be modeled_peak or designated_reference.")

    return TrafficModel(
        profiles, {key: source[key] for key in source_fields}, reference["policy"], designated_hour, policy
    )


def read_traffic_rrhs(path: Path):
    """Require the stored profile column before using the shared Phase 2 reader."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        headers = csv.DictReader(handle).fieldnames or []
    if headers.count("traffic_profile") != 1:
        raise ValueError("The scenario must contain one traffic_profile column.")
    return read_rrhs(path)


def find_peak_hour(hourly_demand):
    """Return the earliest hour attaining the maximum modeled network load."""
    return max(HOURS, key=hourly_demand.__getitem__)
