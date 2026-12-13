"""Cross-platform file locking for guarded workbook operations."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import portalocker


def _lock_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.finance.lock")


@contextmanager
def writer_lock(path: Path) -> Iterator[None]:
    """Acquire a nonblocking cross-process lock for a workbook writer."""
    path = Path(path)
    lock_path = _lock_path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    lock = portalocker.Lock(
        str(lock_path),
        mode="a+",
        timeout=0,
        flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
    )
    try:
        lock.acquire()
    except portalocker.exceptions.LockException as exc:
        raise BlockingIOError(f"Workbook is already locked by another writer: {path}") from exc

    try:
        yield
    finally:
        lock.release()


def _lock_is_held(path: Path, *, mode: str) -> bool:
    try:
        with portalocker.Lock(
            str(path),
            mode=mode,
            timeout=0,
            flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
        ):
            return False
    except portalocker.exceptions.LockException:
        return True
    except OSError:
        # On Windows, an open spreadsheet may deny a second exclusive handle.
        return True


def is_workbook_locked(path: Path) -> bool:
    """Check app-writer and open-workbook locks without platform APIs."""
    path = Path(path)
    lock_path = _lock_path(path)

    if lock_path.exists() and _lock_is_held(lock_path, mode="a+"):
        return True

    if not path.exists():
        return False
    return _lock_is_held(path, mode="rb+")
