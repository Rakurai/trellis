"""The setup-confirmation gate: one seam that task intake will fill in."""

from __future__ import annotations

from pathlib import Path


def require_confirmed_setup(target: Path) -> None:
    """Raise SetupNotConfirmedError unless the engineer confirmed the target's setup.

    A no-op until task intake exists to record the confirmation. `start` and `restart` call it
    through `trellis.operations`.
    """
