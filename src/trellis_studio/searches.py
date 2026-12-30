"""Optional Optimus calls. Keep CLI work off the Studio refresh and approval paths."""

import asyncio
import json
import logging
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from loam.client import Refused
from pydantic import ValidationError

from trellis_studio.api import Optimus, Report
from trellis_studio.atomic_file import write_bytes_atomically
from trellis_studio.errors import InvalidAction

Json = dict[str, Any]

log = logging.getLogger(__name__)

CALL_SECONDS = 30
BUSY_REFRESH_SECONDS = 2.0
IDLE_REFRESH_SECONDS = 30.0


class OptimusFailure(Exception):
    """The CLI failed (exit 2, unusable output, timeout). The message carries a correlation id for local diagnostics."""


class Searches:
    def __init__(self, root: Path, command: str):
        self.root = root
        self.command = command
        self.view: Json | None = None
        self.task: asyncio.Task[None] | None = None
        self.hidden = root / ".trellis" / "dismissed.json"
        self.dismissed = set(json.loads(self.hidden.read_text()) if self.hidden.exists() else [])
        self.description: Json | None = None
        # Durable provenance: every listed report is kept here whether or not it is dismissed.
        self.cache: dict[str, Json] = {}
        self.refreshed_at: float | None = None

    async def call(self, action: str, **args: Any) -> Any:
        """Run one CLI call. Exit 1 is a refusal, any other failure is an OptimusFailure with a correlation id."""
        correlation = uuid.uuid4().hex[:8]
        try:
            proc = await asyncio.create_subprocess_exec(
                self.command,
                action,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError as error:
            log.error("optimus %s [%s]: could not start (%s)", action, correlation, type(error).__name__)
            raise OptimusFailure(f"Optimus could not be started (ref {correlation}).") from error
        try:
            async with asyncio.timeout(CALL_SECONDS):
                out, _ = await proc.communicate(json.dumps(dict(project=str(self.root), **args)).encode())
        except TimeoutError as error:
            log.error("optimus %s [%s]: timed out after %ss", action, correlation, CALL_SECONDS)
            raise OptimusFailure(f"Optimus did not answer in time (ref {correlation}).") from error
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        try:
            value = json.loads(out)
        except ValueError:
            value = None
        code = proc.returncode
        if code == 1 and isinstance(value, dict) and isinstance(value.get("errors"), list):
            raise Refused(value["errors"])
        if code != 0 or value is None:
            # Log only the call name, exit code and output size: never the project path, mandate or output text.
            log.error("optimus %s [%s]: exit %s, %d bytes of output", action, correlation, code, len(out))
            raise OptimusFailure(f"Optimus failed (exit {code}, ref {correlation}). See the Studio log.")
        return value

    async def read_all(self, listed: list[Json]) -> list[str]:
        problems = []
        for row in listed:
            key = row["id"]
            if row.get("error"):
                problems.append(f"Exploration {key} · unreadable report")
                continue
            if self.cache.get(key, {}).get("ended_at"):
                continue
            try:
                record = await self.call("read", id=key)
                if Report.model_validate(record).id != key:
                    raise OptimusFailure("Report identifier mismatch.")
                self.cache[key] = record
            except (Refused, OptimusFailure, ValidationError) as error:
                reason = str(error) if isinstance(error, OptimusFailure) else "unreadable report"
                problems.append(f"Exploration {key} · {reason}")
        return problems

    async def refresh(self) -> None:
        try:
            if self.description is None:
                described = await self.call("describe")
                if not isinstance(described, dict):
                    raise OptimusFailure("Optimus returned an unusable description.")
                self.description = described
            listed = await self.call("list")
            if not isinstance(listed, list) or not all(
                isinstance(row, dict) and isinstance(row.get("id"), str) for row in listed
            ):
                raise OptimusFailure("Optimus returned an unusable list.")
            try:
                activity: Any = await self.call("activity")
            except (OptimusFailure, Refused):
                activity = None
            problems = await self.read_all(listed)
        except Refused as error:
            self.fail(f"Optimus refused: {error}")
            return
        except OptimusFailure as error:
            self.fail(str(error))
            return
        except (KeyError, TypeError):
            self.fail("Optimus returned an unusable response.")
            return
        self.refreshed_at = time.monotonic()
        candidate = dict(
            description=self.description,
            list=listed,
            activity=activity if isinstance(activity, list) else None,
            records=[self.cache[row["id"]] for row in listed if row["id"] in self.cache],
            dismissed=sorted(self.dismissed),
            stale=bool(problems),
            error=" · ".join(problems) or None,
        )

        try:
            Optimus.model_validate(candidate)
        except ValidationError:
            # The envelope is unusable. Individually validated reports are still safe to keep.
            self.description = None
            self.fail("Optimus returned an unusable response.")
            return
        self.view = candidate

    def fail(self, message: str) -> None:
        """Keep the last good data, visibly stale, rather than hiding it."""
        self.refreshed_at = time.monotonic()
        if self.view is None:
            self.view = dict(
                description=self.description,
                list=[],
                activity=None,
                records=[],
                dismissed=sorted(self.dismissed),
                stale=False,
                error=message,
            )
        else:
            self.view = {**self.view, "stale": True, "error": message, "dismissed": sorted(self.dismissed)}

    def due(self) -> bool:
        if self.refreshed_at is None or self.view is None:
            return True
        busy = self.view["activity"] is None or bool(self.view["activity"]) or self.view["error"] is not None
        return time.monotonic() - self.refreshed_at >= (BUSY_REFRESH_SECONDS if busy else IDLE_REFRESH_SECONDS)

    def poll(self) -> Json | None:
        """Return the last view. Optimus is optional: with no installation there is nothing to show."""
        if not shutil.which(self.command):
            if self.view is not None:
                self.fail("Optimus is no longer available.")
            return self.view
        if (self.task is None or self.task.done()) and self.due():
            self.task = asyncio.create_task(self.refresh())
        if self.view is not None:
            return {**self.view, "dismissed": sorted(self.dismissed)}
        return None

    async def close(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def act(self, action: str, args: Json) -> str | None:
        """Run one operator action. Returns the accepted exploration ID for explore, otherwise None."""
        accepted: str | None = None
        if action in ("explore", "stop_search") and not shutil.which(self.command):
            raise InvalidAction("Optimus is not installed, so explorations are unavailable.")
        try:
            if action == "explore":
                started = await self.call("start", mandate=args["mandate"])
                accepted = (
                    started.get("id") if isinstance(started, dict) and isinstance(started.get("id"), str) else None
                )
            elif action == "stop_search":
                await self.call("stop", id=args["id"])
            else:
                if action == "reveal":
                    self.dismissed.discard(args["id"])
                else:
                    self.dismissed.add(args["id"])
                write_bytes_atomically(self.hidden, json.dumps(sorted(self.dismissed)).encode())
        except OptimusFailure as error:
            raise InvalidAction(str(error)) from error
        await self.close()
        self.refreshed_at = None
        self.task = asyncio.create_task(self.refresh())
        return accepted
