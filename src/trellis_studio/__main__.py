"""Starts the studio on the loopback interface."""

import argparse
import logging

import uvicorn

from trellis_studio.app import create_app

HOST = "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(prog="trellis-studio")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host=HOST, port=args.port)


if __name__ == "__main__":
    main()
