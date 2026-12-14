"""Local trusted-entry endpoint: which HTTP-layer defaults leak a submitted value?

Runs a real uvicorn server (loopback, ephemeral port) with FastAPI, submits the canary, then scans
the response bodies and every log record. Safe and unsafe variants are compared.
usage: python exp4_entry_endpoint.py SCRATCH_DIR RESULTS_JSON
"""

import json
import logging
import re
import sys
import threading
import time
from pathlib import Path
from typing import Annotated

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, SecretStr

import lab

SCRATCH = Path(sys.argv[1])
OUT = Path(sys.argv[2])
vault = lab.Vault(SCRATCH / "entry" / "vault.json")
log_lines: list[str] = []


class Capture(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if record.exc_info:
            msg += "\n" + logging.Formatter().formatException(record.exc_info)
        log_lines.append(f"{record.name} {record.levelname} {msg}")


logging.basicConfig(level=logging.DEBUG, handlers=[Capture()], force=True)


class Plain(BaseModel):
    value: Annotated[str, Field(pattern=r"^[a-z]+$")]  # canary violates on purpose


class Secret(BaseModel):
    value: SecretStr = Field(max_length=5)  # canary exceeds on purpose (SecretStr rejects a pattern constraint)


class Entry(BaseModel):
    """Recommended: value accepted as SecretStr; validation failures are scrubbed."""

    value: Annotated[SecretStr, Field(min_length=1, max_length=4096)]


app = FastAPI()


@app.put("/unsafe_query/{handle}")
def unsafe_query(handle: str, value: str) -> dict:
    vault.set(handle, value)
    return {"handle": handle, "set": True}


@app.put("/unsafe_plain/{handle}")
def unsafe_plain(handle: str, body: Plain) -> dict:
    return {"handle": handle, "set": True}


@app.put("/secret_pattern/{handle}")
def secret_pattern(handle: str, body: Secret) -> dict:
    return {"handle": handle, "set": True}


@app.put("/unsafe_boom/{handle}")
def unsafe_boom(handle: str, body: Entry) -> dict:
    raise RuntimeError(f"vault write failed for value {body.value.get_secret_value()}")


@app.put("/safe/{handle}")
def put_safe(handle: str, body: Entry) -> dict:
    vault.set(handle, body.value.get_secret_value())
    return {"handle": handle, "set": True}


@app.put("/safe_boom/{handle}")
def safe_boom(handle: str, body: Entry) -> dict:
    try:
        raise RuntimeError(f"vault write failed for value {body.value.get_secret_value()}")
    except Exception as e:  # noqa: BLE001
        logging.getLogger("trellis_studio").error("trusted entry failed: %s", type(e).__name__)  # class only
        return JSONResponse({"error": {"kind": "trusted_entry_failed", "message": "The value was not stored."}}, status_code=500)


@app.exception_handler(RequestValidationError)
async def scrub_validation(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/safe") or request.url.path.startswith("/safe_boom"):
        errs = [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]  # drop msg/input/ctx
        return JSONResponse({"error": {"kind": "invalid_trusted_entry", "fields": errs}}, status_code=422)
    return await request_validation_exception_handler(request, exc)


@app.put("/safe_pattern/{handle}")
def safe_pattern(handle: str, body: Secret) -> dict:
    return {"ok": True}


def start() -> tuple[uvicorn.Server, str]:
    cfg = uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, log_level="debug")
    server = uvicorn.Server(cfg)
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"


def main() -> None:
    server, base = start()
    c = lab.CANARY
    res: dict = {}
    with httpx.Client(base_url=base, trust_env=False) as http:
        def probe(name: str, method_path: str, **kw):
            log_lines.clear()
            r = http.put(method_path, **kw)
            body = r.text
            res[name] = {
                "status": r.status_code,
                "response_has_canary": c in body,
                "logs_have_canary": any(c in l for l in log_lines),
                "log_lines_with_canary": [re.sub(c, "<CANARY>", l)[:200] for l in log_lines if c in l][:3],
                "response_excerpt": body.replace(c, "<CANARY>")[:260],
            }
        probe("unsafe_query_param", f"/unsafe_query/h1?value={c}")
        probe("unsafe_422_str_pattern_echo", "/unsafe_plain/h1", json={"value": c})
        probe("secretstr_422_pattern_echo", "/secret_pattern/h1", json={"value": c})
        probe("unsafe_500_traceback", "/unsafe_boom/h1", json={"value": c})
        probe("safe_body_ok", "/safe/h1", json={"value": c})
        probe("safe_500_converted", "/safe_boom/h1", json={"value": c})
        probe("safe_422_scrubbed", "/safe_pattern/h1", json={"value": c})
    server.should_exit = True
    stored = json.loads((SCRATCH / "entry" / "vault.json").read_text())
    res["vault_file"] = {"mode": oct((SCRATCH / "entry" / "vault.json").stat().st_mode & 0o777), "keys": sorted(stored)}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


main()
