"""Iterations and Explorations as Optimus's `clo history` and `clo show` return them: read, never derived or ranked.

No card field comes from a commit trailer, or the file layout; the documents say all of it.
"""

from pathlib import Path
from typing import Any

from trellis_studio.errors import ErrorKind, StudioError
from trellis_studio.iteration_documents import Exploration, HistoryPage, Iteration, read_item
from trellis_studio.iteration_files import read_item_file
from trellis_studio.optimus import Optimus


def _refused(command: str, why: str) -> StudioError:
    return StudioError(ErrorKind.RECORD_REFUSED, f"clo {command} printed {why}.")


def _read(command: str, document: Any) -> Iteration | Exploration:
    try:
        return read_item(document)
    except ValueError as error:
        raise _refused(command, f"a document that breaks the contract: {error}") from error


class Iterations:
    def __init__(self, optimus: Optimus, project: Path) -> None:
        self._optimus = optimus
        self._project = project

    def page(self, branch: str, number: int) -> HistoryPage:
        """One page of `branch`, in Optimus's order. A document that breaks the contract fails the read."""
        document: Any = self._optimus.read_history(self._project, branch, number)
        if not isinstance(document, dict) or not isinstance(document.get("items"), list):
            raise _refused("history", "a document with no items")
        page, next_page = document.get("page", number), document.get("next_page")
        if not isinstance(page, int) or isinstance(page, bool) or not (next_page is None or isinstance(next_page, int)):
            raise _refused("history", "a page Trellis cannot read")
        items = [_read("history", item) for item in document["items"]]
        return HistoryPage(branch=branch, page=page, next_page=next_page, items=items)

    def item(self, identifier: str) -> Iteration | Exploration:
        """One item by its id; an Exploration's try answers to its own id."""
        document: Any = self._optimus.read_item(self._project, identifier)
        if not isinstance(document, dict):
            raise _refused("show", "no document")
        return _read("show", document)

    def file(self, identifier: str, path: str) -> tuple[bytes, str]:
        """The bytes and media type of `path`, read only when the item shown now for `identifier` names it."""
        return read_item_file(self.item(identifier), path)
