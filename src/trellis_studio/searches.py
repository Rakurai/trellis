"""Optional Optimus calls. Keep CLI work off the Studio refresh and approval paths."""

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from loam.client import Refused

from trellis_studio.atomic_file import write_bytes_atomically

Json = dict[str, Any]


class Searches:
    def __init__(self, root: Path, command: str):
        self.root = root
        self.command = command
        self.view: Json | None = None
        self.task: asyncio.Task[None] | None = None
        self.hidden = root / ".trellis" / "dismissed.json"
        self.dismissed = set(json.loads(self.hidden.read_text()) if self.hidden.exists() else [])
        self.cache: dict[str, Json] = {}

    async def call(self, action: str, **args: Any) -> Any:
        proc = await asyncio.create_subprocess_exec(
            self.command,
            action,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(30):
                out, _ = await proc.communicate(json.dumps(dict(project=str(self.root), **args)).encode())
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        value = json.loads(out)
        if proc.returncode:
            raise Refused(value["errors"])
        return value

    async def refresh(self) -> None:
        try:
            results: tuple[Any, ...] = await asyncio.gather(
                self.call("describe"), self.call("list"), self.call("activity"), return_exceptions=True
            )
            description, listed, activity = results
            if not isinstance(description, dict) or not isinstance(listed, list):
                self.view = None
                return
            for row in listed:
                key = row["id"]
                if key not in self.dismissed and not self.cache.get(key, {}).get("ended_at"):
                    self.cache[key] = await self.call("read", id=key)
            records = [self.cache[row["id"]] for row in listed if row["id"] not in self.dismissed]
            self.view = dict(
                description=description,
                list=listed,
                activity=activity if isinstance(activity, list) else None,
                records=records,
                dismissed=sorted(self.dismissed),
            )
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            self.view = None

    def poll(self) -> Json | None:
        if not shutil.which(self.command):
            return None
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self.refresh())
        return self.view

    async def close(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def act(self, action: str, args: Json) -> None:
        if action == "explore":
            await self.call("start", mandate=args["mandate"])
        elif action == "stop_search":
            await self.call("stop", id=args["id"])
        else:
            if action == "reveal":
                self.dismissed.discard(args["id"])
            else:
                self.dismissed.add(args["id"])
            write_bytes_atomically(self.hidden, json.dumps(sorted(self.dismissed)).encode())
        await self.close()
        self.task = asyncio.create_task(self.refresh())
