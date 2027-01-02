"""Starts the studio on the loopback interface."""

import argparse
import logging
from pathlib import Path

import uvicorn

from trellis_studio.agent.claude_runtime import ClaudeAgentRuntime
from trellis_studio.app import create_app
from trellis_studio.settings import read_settings

HOST = "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(prog="trellis-studio")
    parser.add_argument("project", nargs="?", type=Path, help="a project directory to open at startup")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    project = args.project.resolve() if args.project else None
    settings = read_settings()
    app = create_app(project_path=project, agent=ClaudeAgentRuntime(settings.agent_model), settings=settings)
    uvicorn.run(app, host=HOST, port=args.port, access_log=False, timeout_graceful_shutdown=2)


if __name__ == "__main__":
    main()
