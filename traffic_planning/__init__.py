"""Hourly C-RAN demand, fixed-layout assignments, and reports."""

from pathlib import Path

from settings import PROJECT_DIR

TRAFFIC_CONFIG = PROJECT_DIR / "traffic_profiles.yaml"
PUBLISHED_FEW_SITES = Path(__file__).with_name("barcelona_20_pool_sites.txt")
