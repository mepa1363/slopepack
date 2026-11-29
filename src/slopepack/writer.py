"""Interprocess lot writer coordination for CLI and Studio on macOS/Linux."""

import inspect
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path

import typer

_ACTIVE = ContextVar[frozenset[Path]]("slopepack_writers", default=frozenset())


@contextmanager
def lot_writer(root: Path) -> Iterator[None]:
    import fcntl

    root = root.resolve()
    held = _ACTIVE.get()
    if root in held:
        yield
        return
    path = root / ".slopepack-write"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        token = _ACTIVE.set(held | {root})
        try:
            yield
        finally:
            _ACTIVE.reset(token)
    finally:
        os.close(fd)


def coordinated[F: Callable](command: F) -> F:
    signature = inspect.signature(command)

    @wraps(command)
    def wrapped(*args, **kwargs):
        arguments = signature.bind(*args, **kwargs)
        arguments.apply_defaults()
        lot = arguments.arguments["lot"]
        if not lot.is_dir():
            return command(*args, **kwargs)
        try:
            with lot_writer(lot):
                studio = lot / ".studio"
                if (studio / "rollback").exists() or (
                    studio / "discarded" / "next-state.json"
                ).exists():
                    typer.echo(
                        "An interrupted Studio job needs recovery. Restart Studio first.", err=True
                    )
                    raise typer.Exit(code=1)
                return command(*args, **kwargs)
        except BlockingIOError as err:
            typer.echo("Another application is writing this lot. Wait and retry.", err=True)
            raise typer.Exit(code=1) from err

    return wrapped
