"""A fake ComfyUI at the HTTP boundary for the installed-resources tests (slice #215), and the contract of the agent's
`list_installed_resources` operation. No real ComfyUI is reached.

The contract is the design's and is independent of the studio's own models. The operation takes `{"kind": null |
"node_types" | "models"}` (null reads both) and answers

    {"kind": "installed_resources", "comfyui_version": str | null,
     "node_types": {"state": "listed", "names": [str], "unlisted": int} | {"state": "unavailable", "message": str},
     "models": {"state": "listed", "models": [{"folder": str, "name": str}], "unlisted": int}
               | {"state": "unavailable", "message": str}}

where a section the agent did not ask for is absent. Everything is read from ComfyUI's HTTP API through the inspector's
injectable transport: `GET /object_info` (the keys only), `GET /models` and `GET /models/<folder>` (file names), and
`GET /system_stats` (`system.comfyui_version` only).

- A node type is listed by the key ComfyUI registers it under. Frontend-only types the completeness rule adds
  (Reroute and the rest) are not listed, because ComfyUI does not list them.
- A model is its folder and its file name: the last segment of whatever ComfyUI lists, split on `/` or `\\`, so no
  directory and no host path survives. Two files that differ only in directory are one entry. Sections are sorted
  (names, then folder and name) and carry no duplicate.
- A name is listed only when it is 1 to 100 letters, digits, `.`, `_`, `+` or `-`, beginning with a letter or digit;
  so is a folder. Anything else is counted in `unlisted` and never shown. A model whose folder is not listable counts
  once per file that folder holds.
- `comfyui_version` is ComfyUI's own version, only where `/system_stats` reports one that is 1 to 32 letters, digits,
  `.`, `+` or `-` beginning with a digit. Neither a node type nor a model file has a version in ComfyUI's API, so none
  is reported for them. Null means ComfyUI did not report one.
- A section ComfyUI cannot answer (connection failure, timeout, an error status, a body that is not JSON or not the
  shape the endpoint has) is `unavailable` with a message in words naming neither the address nor any text from
  ComfyUI, and it has no `names` or `models` key. A listed section that is empty means ComfyUI says nothing is
  installed. Models are one section: if any folder's listing cannot be read the whole section is unavailable, never a
  shorter list. The operation is not a refusal when ComfyUI cannot answer.
- Bad arguments (an unknown kind, a wrong type, an extra field) are refused with reason `invalid_input` in words that
  echo nothing the agent sent.
"""

from collections.abc import Callable, Mapping, Sequence

import httpx

ADDRESS = "http://comfy.test:8188"

PLANT_DESCRIPTION = "PLANT-description-3c9e"
PLANT_DISPLAY = "PLANT-display-3c9e"
PLANT_CATEGORY = "PLANT-category-3c9e"
PLANT_MODULE = "custom_nodes.PLANT-pack-3c9e"
PLANT_DIRECTORY = "PLANT-directory-3c9e"
PLANT_ERROR = "PLANT-error-text-3c9e"
PLANT_ARGV = "PLANT-argv-3c9e"
HOST = "/Users/PLANT-host-3c9e"
WINDOWS_HOST = "C:\\Users\\PLANT-host-3c9e"

VERSION = "0.3.40"


def node_entry(name: str, **extra: object) -> dict[str, object]:
    """An `/object_info` entry as ComfyUI answers it, with the text a node author wrote and the module it loads from."""
    return {
        "input": {"required": {"text": ["STRING", {"default": PLANT_DESCRIPTION}]}},
        "output": ["IMAGE"],
        "name": name,
        "display_name": PLANT_DISPLAY,
        "description": PLANT_DESCRIPTION,
        "python_module": PLANT_MODULE,
        "category": PLANT_CATEGORY,
        **extra,
    }


class FakeComfyUI:
    """Serves ComfyUI's catalogue, model folders and system stats, and records every request it receives.

    `answers` replaces what a path answers with a response or a callable returning one, to model a failing ComfyUI;
    a callable may raise an `httpx` error.
    """

    def __init__(
        self,
        node_types: dict[str, object] | None = None,
        folders: Mapping[str, Sequence[object]] | None = None,
        system: dict[str, object] | None = None,
        answers: dict[str, httpx.Response | Callable[[], httpx.Response]] | None = None,
    ) -> None:
        self.node_types = node_types if node_types is not None else {}
        self.folders: Mapping[str, Sequence[object]] = folders if folders is not None else {}
        self.system = system if system is not None else {"comfyui_version": VERSION, "argv": [PLANT_ARGV]}
        self.answers = answers if answers is not None else {}
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path in self.answers:
            answer = self.answers[path]
            return answer() if callable(answer) else answer
        if path == "/object_info":
            return httpx.Response(200, json=self.node_types)
        if path == "/models":
            return httpx.Response(200, json=list(self.folders))
        if path.startswith("/models/") and path.removeprefix("/models/") in self.folders:
            return httpx.Response(200, json=self.folders[path.removeprefix("/models/")])
        if path == "/system_stats":
            return httpx.Response(200, json={"system": self.system, "devices": []})
        return httpx.Response(404, text=PLANT_ERROR)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]


def unreachable() -> httpx.Response:
    raise httpx.ConnectError(f"{PLANT_ERROR} at {ADDRESS}")


def comfyui_inspector(fake: FakeComfyUI) -> object:
    """The production inspector over the fake, as the studio composes it."""
    from trellis_studio.comfyui import ComfyUIInspector

    return ComfyUIInspector(ADDRESS, fake.transport)


def realistic() -> FakeComfyUI:
    """A ComfyUI with three node types and models in nested directories, under host paths, with text planted in every
    field the inspector could read but must not."""
    return FakeComfyUI(
        node_types={name: node_entry(name) for name in ("KSampler", "LoadImage", "SaveImage")},
        folders={
            "checkpoints": [
                f"sd15/{PLANT_DIRECTORY}/realistic-v5.safetensors",
                "flux-dev.safetensors",
            ],
            "loras": [f"{HOST}/models/loras/style.safetensors", f"{WINDOWS_HOST}\\loras\\style2.safetensors"],
            "vae": [],
        },
    )
