"""The ComfyUI instance that belongs to a project.

ComfyUI lists only the workflows in its user directory, so every project has its own instance, port and directories
under `<project>/comfy`. Models and custom nodes stay in the shared installation.

Studio starts a detached keeper when it opens a project. The keeper runs ComfyUI and stops it once no Studio has the
project open and no work needs it. Switching projects, closing Studio and losing Studio therefore all behave alike.
Run as `python -m trellis_studio.comfyui PROJECT` it is that keeper.
"""

import asyncio
import contextlib
import json
import logging
import shutil
import signal
import socket
import subprocess
import sys
import time
import zlib
from pathlib import Path
from typing import Any

import httpx
from filelock import FileLock, Timeout
from loam.client import Client, Refused
from loam.reader import Reader

from trellis_studio.settings import read_settings

Json = dict[str, Any]

PORTS = range(8200, 8700)
PREFERENCES = ("default/comfy.settings.json", "__manager/config.ini")
KEEPER_SECONDS = 5
STOP_SECONDS = 5
STUDIO_LOCK_SECONDS = STOP_SECONDS + 1
"""How long Studio waits for a project's lock: a keeper holds it while it stops ComfyUI."""

log = logging.getLogger("trellis_studio")


def studio_lock(root: Path) -> FileLock:
    """Held by the Studio that has the project open."""
    return FileLock(root / ".trellis" / "studio.lock", thread_local=False)


def directories(root: Path) -> dict[str, str]:
    comfy = root / "comfy"
    return {
        "workflows_dir": str(comfy / "user" / "default" / "workflows"),
        "input_dir": str(comfy / "input"),
        "output_dir": str(comfy / "output"),
    }


def serves(url: str, root: Path) -> bool:
    """Require all three project directories when reusing an instance."""
    try:
        reply = httpx.get(f"{url}/system_stats", timeout=2, trust_env=False)
        argv = reply.json()["system"]["argv"]
        if not isinstance(argv, list):
            return False
        for folder in ("user", "input", "output"):
            option = f"--{folder}-directory"
            if argv.count(option) != 1 or argv[argv.index(option) + 1] != str(root / "comfy" / folder):
                return False
        return True
    except httpx.TimeoutException:
        raise
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, IndexError, TypeError):
        return False


def taken(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def project_settings(root: Path, saved: Json) -> Json:
    """`saved` pointed at the project's own instance. Its port is kept unless something else now uses it."""
    url = str(saved.get("comfyui_url", ""))
    port = url.rpartition(":")[2]
    keep = port.isdecimal() and int(port) in PORTS and (not taken(int(port)) or serves(url, root))
    if not keep:
        offset = zlib.crc32(str(root).encode()) % len(PORTS)
        free = next(p for p in (*PORTS[offset:], *PORTS[:offset]) if not taken(p))
        url = f"http://127.0.0.1:{free}"
    return {**saved, **directories(root), "comfyui_url": url}


class ComfyUI:
    """Studio's side: point an opened project at its own instance, start the keeper and report readiness."""

    def __init__(self, root: Path, client: Client, install: Path | None) -> None:
        self.root = root
        self.client = client
        self.install = install
        self.url: str | None = None
        self.problem: str | None = None
        self.ready = False
        self.keeper: subprocess.Popen[bytes] | None = None
        self.task: asyncio.Task[None] | None = None

    def open(self) -> None:
        self.task = asyncio.create_task(self._open())

    async def _open(self) -> None:
        while True:
            try:
                project = Reader(self.root).project
                described = await self.client.describe(project.adapter)
                if "comfyui_url" not in described.get("settings", {}):
                    return
                if self.install is None:
                    self.problem = "Set TRELLIS_COMFYUI_DIR to the ComfyUI installation, then restart Studio."
                    self.url = str(project.settings.get("comfyui_url", ""))
                    return
                settings = await asyncio.to_thread(project_settings, self.root, project.settings)
                if settings != project.settings:
                    await self.client.update(str(self.root), settings=settings)
                break
            except (httpx.HTTPError, httpx.InvalidURL):
                await asyncio.sleep(2)  # Loam is not up yet. Studio reports that itself.
            except Refused as error:
                self.url, self.problem = "", f"ComfyUI settings were refused. {error}"
                return
        self.url = settings["comfyui_url"]
        try:
            self.keeper = await asyncio.to_thread(self._start, self.install)
        except OSError as error:
            self.problem = f"ComfyUI could not be started ({type(error).__name__})."

    def _start(self, install: Path) -> subprocess.Popen[bytes]:
        comfy = self.root / "comfy"
        for path in directories(self.root).values():
            Path(path).mkdir(parents=True, exist_ok=True)
        (comfy / ".gitignore").write_text("/user/comfyui.db*\n/temp/\n/*.log\n/*.lock\n")
        for name in PREFERENCES:
            source, target = install / "user" / name, comfy / "user" / name
            if source.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        with (comfy / "comfyui.log").open("ab") as output:
            return subprocess.Popen(
                [sys.executable, "-m", "trellis_studio.comfyui", str(self.root), str(install)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    async def view(self) -> Json | None:
        """Current status, or None for a project that does not use ComfyUI or is not configured yet."""
        if self.url is None:
            return None
        message = self.problem
        if not message:
            with contextlib.suppress(httpx.TimeoutException):  # Busy. Keep the last reading.
                self.ready = await asyncio.to_thread(serves, self.url, self.root)
            if self.ready:
                return {"status": "ready", "url": self.url, "message": None}
            if self.keeper is None or self.keeper.poll() is None:
                return {"status": "starting", "url": self.url, "message": None}
            message = f"Close and reopen the project to start it again. See {self.root / 'comfy' / 'comfyui.log'}"
        return {"status": "stopped", "url": self.url, "message": message}

    async def close(self) -> None:
        """Stop watching. The keeper decides when ComfyUI itself can stop."""
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)


# ---- keeper -------------------------------------------------------------------------------------------------


def command(root: Path, install: Path, port: str) -> list[str]:
    comfy = root / "comfy"
    return [
        str(install / ".venv" / "bin" / "python"),
        "main.py",
        *("--port", port),
        *("--user-directory", str(comfy / "user")),
        *("--input-directory", str(comfy / "input")),
        *("--output-directory", str(comfy / "output")),
        # ComfyUI empties its temp directory on startup, so instances must not share one.
        *("--temp-directory", str(comfy)),
        # With assets on, ComfyUI would otherwise move the installation's shared database into the first project.
        *("--database-url", f"sqlite:///{comfy / 'user' / 'comfyui.db'}"),
    ]


def busy(root: Path, url: str, clo: str) -> bool:
    """Whether a render, Loam work or an exploration still needs ComfyUI. An unclear answer counts as busy."""
    try:
        queue = httpx.get(f"{url}/queue", timeout=5, trust_env=False).json()
        if queue["queue_running"] or queue["queue_pending"]:
            return True
    except httpx.ConnectError:
        pass  # still loading
    except (httpx.HTTPError, ValueError, KeyError):
        return True
    try:
        if asyncio.run(Client().activity(str(root))):
            return True
    except httpx.ConnectError:
        pass  # Loam's work ends with its service
    except (httpx.HTTPError, Refused):
        return True
    if not shutil.which(clo):
        return False
    request = json.dumps({"project": str(root)})
    try:
        reply = subprocess.run([clo, "activity"], input=request, capture_output=True, text=True, timeout=30)
        return reply.returncode != 0 or bool(json.loads(reply.stdout))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return True


def is_open(root: Path) -> bool:
    try:
        with studio_lock(root).acquire(timeout=0):
            return False
    except Timeout:
        return True


def stop(child: subprocess.Popen[bytes]) -> None:
    child.terminate()
    try:
        child.wait(STOP_SECONDS)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def answering(url: str, root: Path) -> bool:
    try:
        return serves(url, root)
    except httpx.TimeoutException:
        return True


def keep(root: Path, install: Path, clo: str) -> None:
    """Run ComfyUI for the project until no Studio has it open and nothing needs it."""
    url = str(Reader(root).project.settings["comfyui_url"])
    only = FileLock(root / "comfy" / "instance.lock")
    while True:
        try:
            only.acquire(timeout=1)
            break
        except Timeout:  # An earlier keeper is running ComfyUI, or is stopping it.
            if answering(url, root) or not is_open(root):
                return
    if answering(url, root):
        return
    child = subprocess.Popen(command(root, install, url.rpartition(":")[2]), cwd=install, stdin=subprocess.DEVNULL)
    try:
        while child.poll() is None:
            time.sleep(KEEPER_SECONDS)
            if is_open(root) or busy(root, url, clo):
                continue
            try:
                with studio_lock(root).acquire(timeout=0):  # A Studio opening now waits for the stop, then restarts it.
                    stop(child)
            except Timeout:
                continue
    finally:
        if child.poll() is None:
            stop(child)
        only.release()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # Take ComfyUI down with the keeper.
    keep(Path(sys.argv[1]), Path(sys.argv[2]), read_settings().clo)
