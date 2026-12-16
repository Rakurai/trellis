"""Trusted values: confidential text the operator registers under a public handle, held only in the operating
system's credential store.

Trellis owns the keying and the handle record. A per-project random id and the handle names live in a project-local
record under `.git/trellis-studio/`; the id and a handle make the credential-store key, so a moved project keeps its
entries and two projects may use one handle. No value is written to any file. The credential store is reached only
through `keyring`'s module functions, so a test redirects it with `keyring.set_keyring`.
"""

import asyncio
import contextlib
import logging
import re
import uuid
from pathlib import Path
from typing import Literal

import keyring
import keyring.backends.fail
from keyring.errors import KeyringError, NoKeyringError, PasswordDeleteError
from pydantic import BaseModel, SecretStr, ValidationError

from trellis_studio.atomic_file import write_json_atomically
from trellis_studio.errors import ErrorKind, StudioError

logger = logging.getLogger("trellis_studio")

HANDLE_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
_SERVICE = "trellis-studio"
_RECORD = "trusted.json"
_HANDLE = re.compile(HANDLE_PATTERN)


class TrustedHandle(BaseModel):
    handle: str
    state: Literal["resolved", "unresolved"]


class TrustedListing(BaseModel):
    store_available: bool
    handles: list[TrustedHandle]


class TrustedOutcome(BaseModel):
    handle: str
    outcome: Literal["registered", "replaced", "deleted"]


class _Record(BaseModel):
    """The project-local record. It holds names and the project's key id, never a value."""

    format: Literal[1]
    project_id: str
    handles: list[str]


def _store_unavailable() -> StudioError:
    return StudioError(
        ErrorKind.TRUSTED_STORE_UNAVAILABLE,
        "This computer has no usable credential store, or it could not be read, so trusted values cannot be used. "
        "The rest of the studio works.",
    )


def _entry_failed() -> StudioError:
    return StudioError(ErrorKind.TRUSTED_ENTRY_FAILED, "The trusted value was not stored. Nothing was changed.")


def _no_store_installed() -> bool:
    return isinstance(keyring.get_keyring(), keyring.backends.fail.Keyring)


class TrustedStore:
    """The trusted values of one open project."""

    def __init__(self, state: Path) -> None:
        self._file = state / _RECORD
        self._changing = asyncio.Lock()

    async def register(self, handle: str, value: SecretStr) -> TrustedOutcome:
        """Store `value` under `handle`, replacing any earlier value. Raises a StudioError and changes nothing."""
        secret = value.get_secret_value()
        async with self._changing:
            try:
                outcome = await asyncio.to_thread(self._register, handle, secret)
            except StudioError as error:
                logger.warning("Trusted value %s not registered: %s", handle, error.kind.value)
                raise
            except Exception as error:
                logger.error("Trusted value %s not registered: %s", handle, type(error).__name__)
                raise _entry_failed() from None
        logger.info("Trusted value %s %s", handle, outcome)
        return TrustedOutcome(handle=handle, outcome=outcome)

    async def delete(self, handle: str) -> TrustedOutcome:
        async with self._changing:
            try:
                await asyncio.to_thread(self._delete, handle)
            except StudioError as error:
                logger.warning("Trusted value %s not deleted: %s", handle, error.kind.value)
                raise
            except Exception as error:
                logger.error("Trusted value %s not deleted: %s", handle, type(error).__name__)
                raise StudioError(
                    ErrorKind.TRUSTED_ENTRY_FAILED, "The trusted value was not deleted. Nothing was changed."
                ) from None
        logger.info("Trusted value %s deleted", handle)
        return TrustedOutcome(handle=handle, outcome="deleted")

    async def listing(self) -> TrustedListing:
        return await asyncio.to_thread(self._listing)

    async def values(self) -> list[str]:
        """Every registered value the credential store holds, for the outbound check. With no handle recorded the
        store is not read. A store that cannot be read raises `trusted_store_unavailable`."""
        return await asyncio.to_thread(self._values)

    def _read(self) -> _Record | None:
        try:
            return _Record.model_validate_json(self._file.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError) as error:
            logger.error("The trusted handle record is unreadable: %s", type(error).__name__)
            raise StudioError(
                ErrorKind.TRUSTED_ENTRY_FAILED,
                "The record of trusted handles in the project's .git/trellis-studio directory cannot be read.",
            ) from None

    @staticmethod
    def _key(record: _Record, handle: str) -> str:
        return f"{record.project_id}:{handle}"

    def _register(self, handle: str, value: str) -> Literal["registered", "replaced"]:
        if _no_store_installed():
            raise _store_unavailable()
        record = self._read() or _Record(format=1, project_id=uuid.uuid4().hex, handles=[])
        replaced = handle in record.handles
        try:
            keyring.set_password(_SERVICE, self._key(record, handle), value)
        except NoKeyringError:
            raise _store_unavailable() from None
        if not replaced:
            updated = record.model_copy(update={"handles": sorted([*record.handles, handle])})
            try:
                write_json_atomically(self._file, updated)
            except BaseException:
                self._discard(record, handle)
                raise
        return "replaced" if replaced else "registered"

    def _delete(self, handle: str) -> None:
        record = self._read()
        if record is None or handle not in record.handles:
            raise StudioError(ErrorKind.TRUSTED_HANDLE_NOT_FOUND, "There is no trusted value with that handle.")
        try:
            keyring.delete_password(_SERVICE, self._key(record, handle))
        except NoKeyringError:
            raise _store_unavailable() from None
        except PasswordDeleteError:
            pass  # the store no longer holds it, which is the state asked for
        remaining = [name for name in record.handles if name != handle]
        write_json_atomically(self._file, record.model_copy(update={"handles": remaining}))

    def _discard(self, record: _Record, handle: str) -> None:
        with contextlib.suppress(KeyringError):
            keyring.delete_password(_SERVICE, self._key(record, handle))

    def _listing(self) -> TrustedListing:
        unavailable = TrustedListing(store_available=False, handles=[])
        if _no_store_installed():
            return unavailable
        record = self._read()
        handles: list[TrustedHandle] = []
        for handle in sorted(record.handles) if record else []:
            try:
                held = keyring.get_password(_SERVICE, self._key(record, handle)) if record else None
            except NoKeyringError:
                return unavailable
            except Exception as error:
                logger.error("The credential store could not be read: %s", type(error).__name__)
                raise _store_unavailable() from None
            handles.append(TrustedHandle(handle=handle, state="resolved" if held is not None else "unresolved"))
        return TrustedListing(store_available=True, handles=handles)

    def _values(self) -> list[str]:
        record = self._read()
        if record is None or not record.handles:
            return []
        values: list[str] = []
        for handle in record.handles:
            try:
                held = keyring.get_password(_SERVICE, self._key(record, handle))
            except Exception as error:
                logger.error("The credential store could not be read: %s", type(error).__name__)
                raise _store_unavailable() from None
            if held is not None:
                values.append(held)
        return values
