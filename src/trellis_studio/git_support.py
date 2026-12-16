"""Running Git for the project: one place for the environment, identity and options every call shares."""

import os
import subprocess
from pathlib import Path

_IDENTITY = ("-c", "user.name=Trellis", "-c", "user.email=trellis@localhost")


def git_environment() -> dict[str, str]:
    """The process environment minus every Git variable, so user configuration and locale cannot reach Git."""
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment["GIT_CONFIG_GLOBAL"] = os.devnull
    environment["GIT_CONFIG_NOSYSTEM"] = "1"
    # The studio reads some Git messages, so Git speaks C whatever the operator's locale (LC_ALL outranks the rest).
    environment["LC_ALL"] = "C"
    environment.pop("LANGUAGE", None)
    return environment


def git_command(directory: Path, *args: str) -> list[str]:
    return [
        "git",
        "-C",
        str(directory),
        *_IDENTITY,
        "-c",
        "commit.gpgsign=false",
        "-c",
        f"core.hooksPath={os.devnull}",
        *args,
    ]


def run_git(
    directory: Path,
    *args: str,
    stdin: bytes | None = None,
    check: bool = True,
    author: tuple[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run Git in `directory` with the fixed Trellis identity and no user configuration, signing or hooks.

    `author` is a (name, email) that replaces the author of a commit this call makes; the committer stays Trellis.
    """
    environment = git_environment()
    if author is not None:
        environment["GIT_AUTHOR_NAME"], environment["GIT_AUTHOR_EMAIL"] = author
    return subprocess.run(
        git_command(directory, *args), env=environment, input=stdin, capture_output=True, check=check
    )
