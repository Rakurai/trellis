"""Minimal project-local SessionStore: one JSONL file per session under a root directory.

Ignores project_key on purpose, so the store belongs to the project directory and survives the
project being moved (the default project_key is the sanitized absolute cwd)."""
import json, os
from pathlib import Path

class FileSessionStore:
    def __init__(self, root):
        self.root = Path(root); self.root.mkdir(parents=True, exist_ok=True)
    def _path(self, key):
        name = key["session_id"] + (("." + key["subpath"].replace("/", "__")) if key.get("subpath") else "")
        return self.root / f"{name}.jsonl"
    async def append(self, key, entries):
        p = self._path(key)
        seen = set()
        if p.exists():
            seen = {json.loads(l).get("uuid") for l in p.open() if l.strip()} - {None}
        with p.open("a") as f:
            for e in entries:
                if e.get("uuid") in seen: continue          # uuid is the idempotency key
                f.write(json.dumps(e) + "\n")
    async def load(self, key):
        p = self._path(key)
        return [json.loads(l) for l in p.open() if l.strip()] if p.exists() else None
    async def list_sessions(self, project_key):
        return [{"session_id": p.stem, "mtime": int(p.stat().st_mtime * 1000)} for p in self.root.glob("*.jsonl") if "." not in p.stem]
    async def delete(self, key):
        self._path(key).unlink(missing_ok=True)
    async def list_subkeys(self, key):
        return []
