"""JSON file persistence with friendly errors and atomic writes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from project_tracker.exceptions import StorageError


class JsonStorage:
    """Read and write a single JSON document on disk.

    Saves are atomic: data is written to a temporary file in the same directory,
    flushed, and moved into place with :func:`os.replace`. A crash or failed
    write therefore cannot leave a half-written data file behind.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path).expanduser()

    def load(self) -> dict[str, Any] | None:
        """Load the JSON object, returning ``None`` when the file does not exist."""

        if not self.path.exists():
            return None
        try:
            raw = self.path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            detail = exc.strerror or str(exc)
            raise StorageError(f"Could not read data file '{self.path}': {detail}.") from exc
        if not raw.strip():
            raise StorageError(
                f"Data file '{self.path}' is empty. Restore it from a backup or delete it to start fresh."
            )
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StorageError(
                f"Data file '{self.path}' is not valid JSON "
                f"(line {exc.lineno}, column {exc.colno}: {exc.msg})."
            ) from exc
        if not isinstance(data, dict):
            raise StorageError(f"Data file '{self.path}' must contain a JSON object at the top level.")
        return data

    def save(self, data: dict[str, Any]) -> None:
        """Atomically write ``data`` as pretty-printed UTF-8 JSON."""

        temp_name: str | None = None
        try:
            payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=self.path.parent,
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception:
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise
            os.replace(temp_name, self.path)
            temp_name = None
        except (TypeError, ValueError) as exc:
            raise StorageError(f"Could not serialize tracker data: {exc}.") from exc
        except OSError as exc:
            detail = exc.strerror or str(exc)
            raise StorageError(f"Could not save data to '{self.path}': {detail}.") from exc
        finally:
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
