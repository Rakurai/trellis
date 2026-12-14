"""Writes the application's OpenAPI document to ``web/openapi.json``."""

import argparse
import json
from pathlib import Path

from trellis_studio.app import create_app

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / "web" / "openapi.json"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m trellis_studio.openapi")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    args.output.write_text(json.dumps(create_app().openapi(), indent=2) + "\n")


if __name__ == "__main__":
    main()
