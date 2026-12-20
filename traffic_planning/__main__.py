"""Generate hourly traffic model results with python -m traffic_planning."""

import argparse
import csv
from pathlib import Path

import yaml

from settings import MIN_DELAY_RESULTS_DIR, PROJECT_DIR, RRHS_FILE

from . import TRAFFIC_CONFIG
from .reporting import export_traffic_model
from .traffic import load_traffic_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=TRAFFIC_CONFIG)
    args = parser.parse_args()
    output = PROJECT_DIR / "results" / "traffic_planning" / "traffic_model"
    try:
        model = load_traffic_model(args.config)
        metadata = export_traffic_model(model, MIN_DELAY_RESULTS_DIR / RRHS_FILE, output)
    except (OSError, ValueError, OverflowError, csv.Error, yaml.YAMLError) as error:
        parser.exit(1, f"Traffic modeling failed. {error}\n")
    print(f"Modeled peak: {metadata['modeled_peak']['hour']}")
    print(f"Reference hour: {metadata['reference_hour']['selected']}")
    print(f"Traffic outputs: {output}")


if __name__ == "__main__":
    main()
