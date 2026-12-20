"""Compatibility entry point for the minimum-delay result audit."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from verify_min_delay import audit, main


if __name__ == "__main__":
    main()
